#!/bin/sh
# Fetch the policy that secpolgenerate recorded on the booted phase-1 image
# (mkqnximage --secpol=develop) and turn it into build/secpol/base_generated.secpol.
#
#   1. build/make_secpol_image.sh gen ; boot it (see that script)
#   2. build/secpol_check.sh gen          # exercises the intended behaviour
#   3. build/secpol/collect_policy.sh     # this script
#
# The raw generator output is kept verbatim next to the base
# (build/secpol/generated_raw.secpol). The base is the raw file with every
# statement about the pf_* types removed: those rules are not taken from the
# generator as text: `pathfuzz secpol` writes them from target.json (the ability
# lists there are the ones read off generated_raw.secpol).
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
export PF_SSH_PORT=${PF_SSH_PORT:-10023}
RAW=$HERE/generated_raw.secpol
BASE=$HERE/base_generated.secpol
"$HERE/../guest.sh" run 'cat /dev/secpolgenerate/policy' | tr -d '\r' > "$RAW.tmp"
grep -q '^type user_root_t;' "$RAW.tmp" || { echo "generator output looks incomplete"; exit 1; }
mv "$RAW.tmp" "$RAW"
{
  echo "# base_generated.secpol -- produced by build/secpol/collect_policy.sh from"
  echo "# generated_raw.secpol (output of /dev/secpolgenerate/policy on the phase-1"
  echo "# image) with all pf_* statements removed. Do not edit by hand; the Pathfuzz"
  echo "# rules are generated from target.json (pathfuzz secpol)."
  awk '
    /^# === Rules for type pf_/ { skip = 1; next }
    /^# === /                   { skip = 0 }
    skip                        { next }
    /^type pf_[a-z_]*;$/        { next }
    {
      gsub(/,pf_[a-z_]+/, "")            # pf type inside a comma list
      gsub(/:pf_[a-z_]+,/, ":")          # pf type first in a list
      if ($0 ~ /:pf_[a-z_]+$/) next      # list held only pf types
      print
    }' "$RAW"
} > "$BASE"
if grep -n 'pf_' "$BASE" | grep -v '^[0-9]*:#' | grep -v '/dev/pf$' ; then
  echo "pf_* statement left in the base (see above)"; exit 1
fi
wc -l "$RAW" "$BASE"
