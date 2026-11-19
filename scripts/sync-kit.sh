#!/usr/bin/env bash
# Vendor stack_kit (and optionally the shared Claude skills) into a stack repository.
#
#   scripts/sync-kit.sh <target-repo>            copy stack_kit/ -> <target-repo>/stack_kit/
#   scripts/sync-kit.sh <target-repo> --skills   also copy skills-shared/* -> <target-repo>/.claude/skills/
#                                                (an existing, different skill is kept; the kit
#                                                 version is left next to it as SKILL.md.kit-new)
set -euo pipefail

KIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="${1:-}"
WITH_SKILLS="${2:-}"

if [[ -z "$TARGET" || ! -d "$TARGET" ]]; then
  echo "usage: scripts/sync-kit.sh <target-repo> [--skills]" >&2
  exit 2
fi
TARGET="$(cd "$TARGET" && pwd)"
if [[ "$TARGET" == "$KIT_DIR" ]]; then
  echo "error: target is the kit itself" >&2
  exit 2
fi

rm -rf "$TARGET/stack_kit"
mkdir -p "$TARGET/stack_kit"
(cd "$KIT_DIR/stack_kit" && find . -type f -not -path '*/__pycache__/*' -not -name '*.pyc' -print0 \
  | while IFS= read -r -d '' f; do mkdir -p "$TARGET/stack_kit/$(dirname "$f")"; cp "$f" "$TARGET/stack_kit/$f"; done)
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$KIT_DIR/stack_kit/__init__.py")"
printf 'Vendored copy of stack_kit %s (komuta-stack-kit). Do not edit here; change the kit and re-run scripts/sync-kit.sh.\n' \
  "$VERSION" > "$TARGET/stack_kit/VENDORED.txt"
echo "stack_kit $VERSION -> $TARGET/stack_kit"

if [[ "$WITH_SKILLS" == "--skills" ]]; then
  mkdir -p "$TARGET/.claude/skills"
  for dir in "$KIT_DIR"/skills-shared/*/; do
    name="$(basename "$dir")"
    if [[ -e "$TARGET/.claude/skills/$name" ]]; then
      # never overwrite a stack's own (possibly customised) skill
      if cmp -s "$dir/SKILL.md" "$TARGET/.claude/skills/$name/SKILL.md"; then
        echo "skill $name up to date"
      else
        cp "$dir/SKILL.md" "$TARGET/.claude/skills/$name/SKILL.md.kit-new"
        echo "WARNING: skill $name differs from the kit; kept yours, kit version saved as .claude/skills/$name/SKILL.md.kit-new (merge by hand, then delete it)" >&2
      fi
    else
      cp -R "$dir" "$TARGET/.claude/skills/$name"
      echo "skill $name -> $TARGET/.claude/skills/$name"
    fi
  done
fi
