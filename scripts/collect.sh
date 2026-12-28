#!/bin/bash
# One pass per runner. Never resubmit from an older Pages checkpoint.
set -euo pipefail
run=$1 packages=$2 baseline=$3 pass=$4
args=(--history site/runs)
if [ -n "$baseline" ] && [ -f "site/runs/$baseline.json" ]; then
	args+=(--baseline "site/runs/$baseline.json")
fi

finished() {
	"$CI_RUN" python3 -m ubci.run finished "$run"
}

if ! finished; then
	if "$CI_RUN" python3 -m ubci.run collect "$run" "${args[@]}"; then
		if [ "$pass" != last ] && ! finished; then
			"$CI_RUN" python3 -m ubci.run submit "$run" "$packages" || echo "check submission results"
		fi
	else
		echo "::warning::could not collect results"
	fi
	if ! "$CI_RUN" scripts/publish-site.sh site "$run"; then
		# The local worktree can contain an unpushed commit that passes
		# publish-site's unchanged-document check.
		"$CI_RUN" scripts/site-checkout.sh site-retry
		"$CI_RUN" scripts/publish-site.sh site-retry "$run"
	fi
fi
if finished; then
	echo "closed=true" >> "$GITHUB_OUTPUT"
elif [ "$pass" = last ]; then
	echo "hardware results still incomplete after the final pass" >&2
	exit 1
fi
