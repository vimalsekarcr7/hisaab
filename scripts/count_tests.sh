#!/bin/sh
# Writes backend/app/test_stats.json (shown on /how.html when the tests folder is not shipped, e.g. on Vercel).
# Run from the repo root after building the test image: sh scripts/count_tests.sh
set -e
CASES=$(docker run --rm -e SARVAM_API_KEY= hisaab-finale-test python -m pytest --collect-only -q -p no:cacheprovider 2>/dev/null | grep -oE "^[0-9]+ tests? collected" | grep -oE "^[0-9]+")
FUNCS=$(grep -rhE "^\s*(async\s+)?def test_" backend/tests/*.py | wc -l | tr -d ' ')
FILES=$(ls backend/tests/test_*.py | wc -l | tr -d ' ')
printf '{"cases": %s, "functions": %s, "files": %s, "counted_on": "%s"}\n' "$CASES" "$FUNCS" "$FILES" "$(date +%Y-%m-%d)" > backend/app/test_stats.json
cat backend/app/test_stats.json
