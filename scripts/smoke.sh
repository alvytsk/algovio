#!/usr/bin/env bash
# End-to-end smoke test against a running stack (`make up && make seed`).
#
# Walks the whole vertical flow the way the frontend does: list problems, fetch
# one, run the public tests, submit against the hidden tests, and follow the
# submission until it reaches a terminal status.
set -euo pipefail

API="${API_BASE_URL:-http://localhost:8000}"
SLUG="${PROBLEM_SLUG:-two-sum}"
TIMEOUT_SECONDS="${SMOKE_TIMEOUT_SECONDS:-90}"

command -v curl >/dev/null || { echo "curl is required" >&2; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }

pass() { printf '  \033[32mok\033[0m   %s\n' "$1"; }
fail() { printf '  \033[31mFAIL\033[0m %s\n' "$1" >&2; exit 1; }

json() { python3 -c 'import json,sys; print(json.load(sys.stdin)'"$1"')'; }

ACCEPTED_SOLUTION='class Solution:
    def two_sum(self, nums: list[int], target: int) -> list[int]:
        seen: dict[int, int] = {}
        for index, value in enumerate(nums):
            if target - value in seen:
                return [seen[target - value], index]
            seen[value] = index
        return []
'

WRONG_SOLUTION='class Solution:
    def two_sum(self, nums: list[int], target: int) -> list[int]:
        return [0, 1]
'

TYPESCRIPT_SOLUTION='class Solution {
  twoSum(nums: number[], target: number): number[] {
    const seen = new Map<number, number>();
    for (let i = 0; i < nums.length; i++) {
      const found = seen.get(target - nums[i]);
      if (found !== undefined) return [found, i];
      seen.set(nums[i], i);
    }
    return [];
  }
}
'

post_source() { # $1 = endpoint (run|submit), $2 = source, $3 = language (default python)
  python3 -c '
import json, sys
print(json.dumps({"sourceCode": sys.argv[1], "language": sys.argv[2]}))
' "$2" "${3:-python}" \
    | curl --silent --show-error --fail-with-body \
        --header 'content-type: application/json' \
        --data @- "${API}/api/v1/problems/${SLUG}/${1}"
}

await_terminal() { # $1 = submission id -> prints the final verdict
  local deadline=$((SECONDS + TIMEOUT_SECONDS))
  local status verdict
  while ((SECONDS < deadline)); do
    local body
    body=$(curl --silent --fail-with-body "${API}/api/v1/submissions/${1}")
    status=$(printf '%s' "$body" | json '["status"]')
    case "$status" in
      completed | failed | cancelled)
        printf '%s' "$body" | json '["verdict"]'
        return 0
        ;;
    esac
    sleep 1
  done
  echo "timed out after ${TIMEOUT_SECONDS}s (last status: ${status:-unknown})" >&2
  return 1
}

echo "Algovio smoke test → ${API}"

curl --silent --fail-with-body "${API}/api/v1/health" >/dev/null || fail "health endpoint"
pass "health"

count=$(curl --silent --fail-with-body "${API}/api/v1/problems" | json '.__len__()')
[[ "$count" -ge 1 ]] || fail "expected at least one seeded problem (did you run 'make seed'?)"
pass "problem list (${count})"

detail=$(curl --silent --fail-with-body "${API}/api/v1/problems/${SLUG}")
title=$(printf '%s' "$detail" | json '["title"]')
pass "problem detail (${title})"

languages=$(printf '%s' "$detail" | json '["languages"]')
pass "languages ${languages}"

filtered=$(curl --silent --fail-with-body "${API}/api/v1/problems?language=typescript" | json '.__len__()')
[[ "$filtered" -ge 1 ]] || fail "?language=typescript returned no problems"
pass "list filtered by language (${filtered})"

# Hidden tests must never be reachable through the API.
printf '%s' "$detail" | python3 -c '
import json, sys

FORBIDDEN = ("hidden", "bundle", "reference")


def keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from keys(value)
    elif isinstance(node, list):
        for item in node:
            yield from keys(item)


leaked = [k for k in keys(json.load(sys.stdin)) if any(f in k.lower() for f in FORBIDDEN)]
if leaked:
    sys.exit("problem payload exposes: " + ", ".join(sorted(set(leaked))))
' || fail "hidden test data reachable through the API"
pass "no hidden test data in the problem payload"

run_id=$(post_source run "$ACCEPTED_SOLUTION" | json '["submissionId"]')
verdict=$(await_terminal "$run_id") || fail "run did not finish"
[[ "$verdict" == "accepted" ]] || fail "run: expected accepted, got ${verdict}"
pass "run → accepted"

submit_id=$(post_source submit "$ACCEPTED_SOLUTION" | json '["submissionId"]')
verdict=$(await_terminal "$submit_id") || fail "submit did not finish"
[[ "$verdict" == "accepted" ]] || fail "submit: expected accepted, got ${verdict}"
pass "submit → accepted"

ts_run_id=$(post_source run "$TYPESCRIPT_SOLUTION" typescript | json '["submissionId"]')
verdict=$(await_terminal "$ts_run_id") || fail "typescript run did not finish"
[[ "$verdict" == "accepted" ]] || fail "typescript run: expected accepted, got ${verdict}"
pass "run (typescript) → accepted"

ts_submit_id=$(post_source submit "$TYPESCRIPT_SOLUTION" typescript | json '["submissionId"]')
verdict=$(await_terminal "$ts_submit_id") || fail "typescript submit did not finish"
[[ "$verdict" == "accepted" ]] || fail "typescript submit: expected accepted, got ${verdict}"
pass "submit (typescript) → accepted"

wrong_id=$(post_source submit "$WRONG_SOLUTION" | json '["submissionId"]')
verdict=$(await_terminal "$wrong_id") || fail "wrong submission did not finish"
[[ "$verdict" == "wrong_answer" ]] || fail "submit: expected wrong_answer, got ${verdict}"
pass "submit → wrong_answer"

history=$(curl --silent --fail-with-body "${API}/api/v1/problems/${SLUG}/submissions" | json '.__len__()')
[[ "$history" -ge 5 ]] || fail "expected at least 5 submissions in the history, got ${history}"
pass "submission history (${history})"

echo "all smoke checks passed"
