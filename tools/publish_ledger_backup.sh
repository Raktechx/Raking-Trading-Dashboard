#!/usr/bin/env bash
# Run only from a clean main checkout. Publish a validated projection to a
# dedicated branch; no raw source files, no force push and no main push.
set -euo pipefail
branch=paper-ledger-backups
marker=.paper-ledger-backups
marker_text='Raking public modeled paper ledger backups v1'
root="$(git rev-parse --show-toplevel)"
cd "$root"
[[ "$(git symbolic-ref --short HEAD)" == main ]] || { echo 'Backup requires main.'; exit 1; }
[[ -z "$(git status --porcelain)" ]] || { echo 'Backup requires clean checkout.'; exit 1; }

temp="$(mktemp -d)"
worktree="$temp/branch"
cleanup() {
    git worktree remove --force "$worktree" >/dev/null 2>&1 || true
    rm -rf -- "$temp"
}
trap cleanup EXIT
mkdir "$temp/export"
source_commit="$(git rev-parse HEAD)"
python -m raking.ledger_backup --root "$root" --source-commit "$source_commit" --output-dir "$temp/export"
shopt -s nullglob
exports=("$temp/export"/ledger-*.json)
[[ ${#exports[@]} == 1 ]] || { echo 'Expected one backup artifact.'; exit 1; }
export_file="${exports[0]}"
filename="${export_file##*/}"
[[ "$filename" =~ ^ledger-[0-9]{4}-[0-9]{2}-[0-9]{2}\.json$ ]]
python -m raking.ledger_backup --verify "$export_file"
printf '%s\n' "$marker_text" > "$temp/marker"

# A network/authentication failure is not the same as an absent branch.
remote_ref="$(git ls-remote --heads origin "refs/heads/$branch")"
if [[ -n "$remote_ref" ]]; then
    git fetch --no-tags origin "refs/heads/$branch"
    # Validate the remote tree before checking it out. NUL-delimited records
    # prevent special names bypassing the path allowlist.
    git ls-tree -rz --full-tree FETCH_HEAD > "$temp/tree"
    while IFS= read -r -d '' entry; do
        metadata="${entry%%$'\t'*}"
        name="${entry#*$'\t'}"
        [[ "$metadata" =~ ^100644\ blob\ [a-f0-9]{40}$ ]] || { echo 'Backup branch entry type invalid.'; exit 1; }
        [[ "$name" == "$marker" || "$name" =~ ^ledger-[0-9]{4}-[0-9]{2}-[0-9]{2}\.json$ ]] ||
            { echo 'Backup branch contains unexpected path.'; exit 1; }
    done < "$temp/tree"
    git show "FETCH_HEAD:$marker" > "$temp/existing-marker" ||
        { echo 'Backup branch marker missing.'; exit 1; }
    cmp -s "$temp/marker" "$temp/existing-marker" ||
        { echo 'Backup branch marker invalid.'; exit 1; }
    git worktree add --detach "$worktree" FETCH_HEAD
    # Existing date-stamped artifacts must also remain valid public backups.
    for previous in "$worktree"/ledger-*.json; do
        python -m raking.ledger_backup --verify "$previous" >/dev/null
    done
    if [[ -e "$worktree/$filename" ]]; then
        echo 'Date-stamped backup already exists and is valid; left unchanged.'
        exit 0
    fi
else
    # An orphan in the isolated worktree has no original tracked files.
    git worktree add --detach --no-checkout "$worktree" HEAD
    git -C "$worktree" switch --orphan "$branch"
    cp -- "$temp/marker" "$worktree/$marker"
    git -C "$worktree" add -- "$marker"
fi
cp -- "$export_file" "$worktree/$filename"
git -C "$worktree" add -- "$filename"
git -C "$worktree" -c user.name=raking-bot -c user.email=actions@users.noreply.github.com \
    commit -m "weekly public paper ledger backup $filename"
git -C "$worktree" push origin "HEAD:refs/heads/$branch"
