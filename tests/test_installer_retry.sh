#!/usr/bin/env bash
# Проверяет повторы на детерминированных ответах OpenCode.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/project" "$work/bin"
cp -R "$root"/{.opencode,agent,templates,tests,app.py,conflicts.py,demo_data.py,scheduler.py,schema.sql} "$work/project/"
ln -s "$root/.venv" "$work/project/.venv"
export SPECTR_ORIGINAL="$root" SPECTR_COUNTER="$work/count"
export PATH="$work/bin:$PATH"

cat > "$work/bin/opencode" <<'TOOL'
#!/usr/bin/env bash
set -euo pipefail
read -r count < "$SPECTR_COUNTER"
count=$((count + 1))
printf '%s\n' "$count" > "$SPECTR_COUNTER"
prompt="${!#}"
if [[ "$SPECTR_MODE" == quota ]]; then
  mkdir -p "$XDG_DATA_HOME/opencode/log"
  echo 'error="AI_APICallError: Free usage limit reached."' > "$XDG_DATA_HOME/opencode/log/opencode.log"
  exec sleep 8
fi
if [[ "$SPECTR_MODE" == unavailable ]]; then
  exit 8
fi
if [[ "$SPECTR_MODE" == incomplete || ("$SPECTR_MODE" == format && "$count" == 1) ]]; then
  printf 'Неполный ответ\n'
  exit 0
fi
if [[ "$SPECTR_MODE" == repair && "$count" -gt 2 ]]; then
  [[ "$prompt" == *test_half_open_intervals_and_independent_kit* ]]
fi
read -ra files <<< "$(sed -n 's/^Requested paths: //p' <<< "$prompt")"
for file in "${files[@]}"; do
  printf '<<<FILE %s>>>\n' "$file"
  if [[ "$SPECTR_MODE" == repair && "$count" == 1 && "$file" == conflicts.py ]]; then
    printf 'def pair_conflicts(first, second):\n    return []\n'
  else
    cat "$SPECTR_ORIGINAL/$file"
  fi
  printf '<<<END FILE>>>\n'
done
TOOL
chmod +x "$work/bin/opencode"

cd "$work/project"
check() {
  local scenario="$1" code="$2" calls="$3" status=0
  printf '0\n' > "$SPECTR_COUNTER"
  SPECTR_MODE="$scenario" bash agent/generate.sh > "$work/$scenario.log" 2>&1 || status=$?
  if [[ "$status" != "$code" || "$(cat "$SPECTR_COUNTER")" != "$calls" ]]; then
    cat "$work/$scenario.log" >&2
    echo "Неожиданный результат сценария $scenario." >&2
    exit 1
  fi
  for file in conflicts.py demo_data.py templates/{schedule,unplaced}.html; do
    cmp "$file" "$SPECTR_ORIGINAL/$file"
  done
  printf 'Проверено: %s\n' "$scenario"
}

check format 0 3
check repair 0 4
check incomplete 1 2
check unavailable 2 1
check quota 2 1
grep -q 'исчерпании бесплатного лимита' "$work/quota.log"
