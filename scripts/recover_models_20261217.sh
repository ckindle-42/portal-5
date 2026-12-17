#!/usr/bin/env bash
set -u

ROOT=$(cd "$(dirname "$0")/.." && pwd)
PACK="$ROOT/config/modelfiles/recovered_20261217"
MANIFEST="$PACK/manifest.tsv"
FETCHES="$PACK/fetches.tsv"
PROPOSAL="$PACK/backends_repoint.proposal.diff"
BLOB_DIR="${OLLAMA_BLOB_DIR:-/Volumes/data01/ollama/models/blobs}"
STAGING="${RECOVER_STAGING:-/Volumes/data01/model_staging/recover_20261217}"

MODE=dry
case "${1:-}" in
  "" | --dry-run) MODE=dry ;;
  --apply) MODE=apply ;;
  --restore-present) MODE=restore-present ;;
  *)
    echo "usage: $0 [--dry-run|--apply|--restore-present]" >&2
    exit 2
    ;;
esac

if [[ ! -f $MANIFEST || ! -f $FETCHES ]]; then
  echo "missing $MANIFEST or $FETCHES" >&2
  exit 2
fi

BACKUP=""
if [[ $MODE == apply ]]; then
  BACKUP="$ROOT/coding_task/scratch/recover_20261217/$(date +%Y%m%dT%H%M%S)"
  mkdir -p "$BACKUP"
fi

echo "MODE $MODE"
echo "PROPOSAL $PROPOSAL (not applied)"
if [[ $MODE == apply ]]; then
  echo "BACKUP $BACKUP"
else
  echo "BACKUP none (dry-run does not write)"
fi

workdir=$(mktemp -d "${TMPDIR:-/tmp}/recover-models.XXXXXX")
trap 'rm -rf "$workdir"' EXIT

declare -i N_IDENTICAL=0 N_SAME=0 N_SKIP=0 N_CREATE=0 N_FAIL=0

fetch_row() {
  local sha=$1
  awk -F '\t' -v s="$sha" 'NR > 1 && $1 == s { print; exit }' "$FETCHES"
}

blob_file() {
  printf '%s/sha256-%s' "$BLOB_DIR" "$1"
}

sha256_file() {
  shasum -a 256 "$1" | awk '{print $1}'
}

# Prints the local path, or "NEED <method>" / "MISSING <why>" on stdout.
resolve_sha() {
  local sha=$1
  local path bytes got method a
  path=$(blob_file "$sha")
  if [[ -f $path ]]; then
    if [[ $MODE == apply || $MODE == restore-present ]]; then
      got=$(sha256_file "$path")
      if [[ $got != "$sha" ]]; then
        echo "MISSING blob sha is $got"
        return 1
      fi
    fi
    echo "$path"
    return 0
  fi
  local row
  row=$(fetch_row "$sha")
  if [[ -z $row ]]; then
    echo "MISSING no blob and no fetch row"
    return 1
  fi
  method=$(printf '%s' "$row" | awk -F '\t' '{print $2}')
  a=$(printf '%s' "$row" | awk -F '\t' '{print $3}')
  bytes=$(printf '%s' "$row" | awk -F '\t' '{print $6}')
  case $method in
    staged)
      if [[ ! -f $a ]]; then
        echo "MISSING staged file absent"
        return 1
      fi
      if [[ -n $bytes && $bytes != 0 ]]; then
        got=$(stat -f '%z' "$a")
        if [[ $got != "$bytes" ]]; then
          echo "MISSING staged size $got != $bytes"
          return 1
        fi
      fi
      if [[ $MODE == apply || $MODE == restore-present ]]; then
        got=$(sha256_file "$a")
        if [[ $got != "$sha" ]]; then
          echo "MISSING staged sha is $got"
          return 1
        fi
      fi
      echo "$a"
      ;;
    unavailable)
      echo "MISSING $a"
      return 1
      ;;
    hf | scp)
      if [[ $MODE != apply && $MODE != restore-present ]]; then
        echo "NEED $method"
        return 0
      fi
      mkdir -p "$STAGING"
      local dest="$STAGING/sha256-$sha"
      if [[ $method == scp ]]; then
        scp "$a" "$dest" || {
          echo "MISSING scp failed"
          return 1
        }
      else
        local repo filename revision dir gotpath
        repo=$(printf '%s' "$row" | awk -F '\t' '{print $3}')
        filename=$(printf '%s' "$row" | awk -F '\t' '{print $4}')
        revision=$(printf '%s' "$row" | awk -F '\t' '{print $5}')
        dir="$STAGING/$sha"
        mkdir -p "$dir"
        if ! gotpath=$(uv run python - "$repo" "$filename" "$revision" "$dir" << 'PY'
import sys
from huggingface_hub import hf_hub_download

repo, filename, revision, dest = sys.argv[1:5]
print(hf_hub_download(repo_id=repo, filename=filename, revision=revision or "main", local_dir=dest))
PY
        ); then
          echo "MISSING hf download failed"
          return 1
        fi
        dest=$gotpath
      fi
      if [[ -n $bytes && $bytes != 0 ]]; then
        got=$(stat -f '%z' "$dest")
        if [[ $got != "$bytes" ]]; then
          echo "MISSING fetched size $got != $bytes"
          return 1
        fi
      fi
      got=$(sha256_file "$dest")
      if [[ $got != "$sha" ]]; then
        echo "MISSING fetched sha is $got"
        return 1
      fi
      echo "$dest"
      ;;
    *)
      echo "MISSING unknown fetch method $method"
      return 1
      ;;
  esac
}

prepare_modelfile() {
  local src=$1 dst=$2
  : >"$dst"
  local line sha resolved
  while IFS= read -r line || [[ -n $line ]]; do
    if [[ $line == FROM\ * ]]; then
      sha=$(printf '%s' "$line" | grep -oE 'sha256-[0-9a-f]{64}' | head -1 | sed 's/^sha256-//')
      if [[ -n $sha && ! -f ${line#FROM } ]]; then
        resolved=$(resolve_sha "$sha") || {
          echo "$resolved"
          return 1
        }
        case $resolved in
          NEED\ *)
            echo "$resolved"
            return 2
            ;;
          MISSING\ *)
            echo "$resolved"
            return 1
            ;;
          *)
            printf 'FROM %s\n' "$resolved" >>"$dst"
            ;;
        esac
        continue
      fi
    fi
    printf '%s\n' "$line" >>"$dst"
  done <"$src"
}

classify() {
  local expect=$1 show=$2 match=$3 flags=$4 weights=$5
  python3 - "$expect" "$show" "$match" "$flags" "$weights" << 'PY'
import re, sys
expect_path, show_path, match, flags, weights = sys.argv[1:6]
flagset = {item for item in flags.split(",") if item}
text_expect = open(expect_path, encoding="utf-8").read() if expect_path else ""
text_show = open(show_path, encoding="utf-8").read() if show_path else ""

def drop_template(text):
    out = []
    skip = False
    for line in text.splitlines():
        if line.startswith("TEMPLATE"):
            skip = True
            continue
        if skip:
            if re.match(r"^(PARAMETER|RENDERER|PARSER|SYSTEM|CAPABILITY|ADAPTER|LICENSE|FROM)\b", line):
                skip = False
            else:
                continue
        out.append(line)
    return "\n".join(out)

def norm_line(line):
    m = re.match(r"^(PARAMETER \S+ )(.+)$", line)
    if not m:
        return line
    raw = m.group(2).strip()
    try:
        num = float(raw)
    except ValueError:
        return line
    if num.is_integer():
        return m.group(1) + str(int(num))
    return m.group(1) + format(num, "g")

def directives(text):
    if "ignore-template" in flagset:
        text = drop_template(text)
    lines = text.splitlines()
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.startswith("#"):
            i += 1
            continue
        if line.startswith("FROM "):
            i += 1
            continue
        if line.startswith("LICENSE"):
            if line.count('"""') >= 2:
                i += 1
                continue
            if '"""' in line:
                i += 1
                while i < len(lines) and '"""' not in lines[i]:
                    i += 1
                i += 1
                continue
            i += 1
            continue
        out.append(norm_line(line))
        i += 1
    return out

def shas(text):
    return re.findall(r"sha256-([0-9a-f]{64})", text)

exp = directives(text_expect)
got = directives(text_show)
exp_shas = shas(text_expect)
got_shas = shas(text_show)
need = [item for item in weights.split(",") if item]
missing_sha = [item for item in need if item not in got_shas]
problems = []
if missing_sha:
    problems.append("missing-sha " + ",".join(item[:12] for item in missing_sha))
if "forbid-renderer" in flagset and any(line.startswith("RENDERER ") for line in got):
    problems.append("renderer present")
if match == "exact":
    if sorted(exp) != sorted(got):
        missing = [line for line in exp if line not in got]
        extra = [line for line in got if line not in exp]
        if missing:
            problems.append("missing " + " | ".join(missing[:4]))
        if extra:
            problems.append("extra " + " | ".join(extra[:4]))
    if sorted(set(exp_shas)) != sorted(set(got_shas)):
        problems.append("from-sha differ")
else:
    missing = [line for line in exp if line not in got]
    if missing:
        problems.append("missing " + " | ".join(missing[:4]))
    absent = [item for item in exp_shas if item not in got_shas]
    if absent:
        problems.append("from-sha missing " + ",".join(item[:12] for item in absent))
template_note = ""
if "template-is-difference" in flagset and any(line.startswith("TEMPLATE") for line in text_show.splitlines()):
    template_note = "show has TEMPLATE"
if problems:
    msg = "; ".join(problems)
    if template_note:
        msg = msg + "; " + template_note
    print("DIFF\t" + msg)
elif template_note:
    print("DIFF\t" + template_note)
elif not exp:
    print("SAME\tweight sha matches; no Modelfile lines were recorded")
elif match == "exact":
    print("SAME\tweight sha and Modelfile lines match")
else:
    print("SAME\tweight sha and recorded lines match")
PY
}

emit() {
  local tag=$1 original=$2 action=$3 class=$4 detail=$5
  printf '%s\t%s\t%s\t%s\t%s\n' "$tag" "$original" "$action" "$class" "$detail"
  case $class in
    IDENTICAL) N_IDENTICAL+=1 ;;
    SAME-FAMILY) N_SAME+=1 ;;
    SKIPPED) N_SKIP+=1 ;;
  esac
  if [[ $action == would-create || $action == create ]]; then
    N_CREATE+=1
  fi
}

backup_tag() {
  local tag=$1
  local safe
  safe=$(printf '%s' "$tag" | tr '/:' '__')
  if ollama show "$tag" --modelfile >"$BACKUP/$safe.modelfile" 2>"$BACKUP/$safe.err"; then
    rm -f "$BACKUP/$safe.err"
  else
    echo ABSENT >"$BACKUP/$safe.absent"
  fi
}

# restore_present: reseat a present tag whose Modelfile differs from the original.
# First `ollama cp <tag> <tag>-reseat-20261217` preserves the current operational
# artifact (never removed), then recreates <tag> from the original Modelfile and
# verifies the created digest/params with `ollama show --modelfile`. No `ollama rm`,
# no blob deletion.
restore_present() {
  local tag=$1 weights=$2 expect=$3 match=$4 flags=$5
  local safe prep verdict kind why
  safe=$(printf '%s' "$tag" | tr '/:' '__')
  if ! ollama cp "$tag" "${tag}-reseat-20261217" >"$workdir/cp.out" 2>"$workdir/cp.err"; then
    emit "$tag" "$weights" "skip" "SKIPPED" "restore-present: ollama cp failed: $(tr '\n' ' ' <"$workdir/cp.err")"
    N_FAIL+=1
    return
  fi
  prepared="$workdir/prepared.Modelfile"
  prep=$(prepare_modelfile "$expect" "$prepared" || true)
  if [[ $prep == NEED\ * || $prep == MISSING\ * || ! -s $prepared ]]; then
    emit "$tag" "$weights" "skip" "SKIPPED" "restore-present: prepare failed: $prep"
    N_FAIL+=1
    return
  fi
  if ! ollama create "$tag" -f "$prepared" >"$workdir/create.out" 2>"$workdir/create.err"; then
    emit "$tag" "$weights" "create" "SKIPPED" "restore-present: ollama create failed: $(tr '\n' ' ' <"$workdir/create.err")"
    N_FAIL+=1
    return
  fi
  if ! ollama show "$tag" --modelfile >"$workdir/show.txt" 2>"$workdir/show.err"; then
    emit "$tag" "$weights" "create" "SKIPPED" "restore-present: ollama show failed after create"
    N_FAIL+=1
    return
  fi
  verdict=$(classify "$expect" "$workdir/show.txt" "$match" "$flags" "$weights")
  kind=${verdict%%$'\t'*}
  why=${verdict#*$'\t'}
  if [[ $kind == SAME ]]; then
    emit "$tag" "$weights" "create" "IDENTICAL" "$why"
  else
    emit "$tag" "$weights" "create" "SAME-FAMILY" "$why"
  fi
}

echo "tag	original	action	class	detail"
while IFS=$'\t' read -r tag mode match weights modelfile flags detail; do
  [[ $tag == tag || -z ${tag:-} ]] && continue
  [[ $weights == "-" ]] && weights=
  [[ $modelfile == "-" ]] && modelfile=
  [[ $flags == "-" ]] && flags=
  [[ $detail == "-" ]] && detail=
  showf="$workdir/show.txt"
  expect="$PACK/$modelfile"
  if [[ -z $modelfile ]]; then
    expect=""
  elif [[ ! -f $expect ]]; then
    emit "$tag" "$weights" "skip" "SKIPPED" "missing modelfile $modelfile"
    N_FAIL+=1
    continue
  fi
  present=0
  if ollama show "$tag" --modelfile >"$showf" 2>"$workdir/show.err"; then
    present=1
  else
    if grep -Eiq 'not found|does not exist' "$workdir/show.err"; then
      : >"$showf"
    else
      emit "$tag" "$weights" "skip" "SKIPPED" "ollama show failed; refusing to assume tag is absent: $(tr '\n' ' ' <"$workdir/show.err")"
      N_FAIL+=1
      continue
    fi
  fi

  fetch_note=""
  blob_gap=""
  can_build=1
  if [[ -n $weights ]]; then
    IFS=',' read -r -a sha_list <<<"$weights"
    for sha in "${sha_list[@]}"; do
      resolved=$(resolve_sha "$sha" || true)
      case $resolved in
        NEED\ *) fetch_note="${fetch_note}would-fetch ${resolved#NEED } $sha; " ; can_build=1 ;;
        MISSING\ *) fetch_note="${fetch_note}${resolved#MISSING }; " ; blob_gap="${blob_gap}${sha} " ; can_build=0 ;;
        "") fetch_note="${fetch_note}unresolved $sha; " ; can_build=0 ;;
      esac
    done
  fi

  if [[ $mode == skip ]]; then
    emit "$tag" "$weights" "skip" "SKIPPED" "${detail}"
    continue
  fi
  if [[ $mode == create-if-blob && $can_build -eq 0 ]]; then
    emit "$tag" "$weights" "skip" "SKIPPED" "${fetch_note}${detail}"
    continue
  fi
  if [[ $mode == create && $can_build -eq 0 ]]; then
    emit "$tag" "$weights" "skip" "SKIPPED" "${fetch_note}${detail}"
    continue
  fi

  verdict="DIFF	tag absent"
  kind=""
  why=""
  if [[ $present -eq 1 ]]; then
    verdict=$(classify "${expect:-/dev/null}" "$showf" "$match" "$flags" "$weights")
    kind=${verdict%%$'\t'*}
    why=${verdict#*$'\t'}
  else
    kind=DIFF
    why="tag absent"
  fi

  if [[ $kind == SAME && -n $blob_gap ]]; then
    emit "$tag" "$weights" "none" "SAME-FAMILY" "blob absent ${blob_gap}; ${detail}"
    continue
  fi
  if [[ $kind == SAME ]]; then
    emit "$tag" "$weights" "none" "IDENTICAL" "$why"
    continue
  fi

  if [[ $mode == verify ]]; then
    emit "$tag" "$weights" "none" "SAME-FAMILY" "$why; $detail"
    continue
  fi

  if [[ $present -eq 1 ]]; then
    if [[ $MODE == restore-present && $kind != SAME ]]; then
      restore_present "$tag" "$weights" "$expect" "$match" "$flags"
      continue
    fi
    emit "$tag" "$weights" "skip" "SKIPPED" "existing tag protected; $why; $detail"
    continue
  fi

  if [[ $MODE == dry ]]; then
    emit "$tag" "$weights" "would-create" "SAME-FAMILY" "${fetch_note}${why}; ${detail}"
    continue
  fi

  backup_tag "$tag"
  prepared="$workdir/prepared.Modelfile"
  prep=$(prepare_modelfile "$expect" "$prepared" || true)
  if [[ $prep == NEED\ * || $prep == MISSING\ * || ! -s $prepared ]]; then
    emit "$tag" "$weights" "skip" "SKIPPED" "prepare failed: $prep"
    N_FAIL+=1
    continue
  fi
  if ! ollama create "$tag" -f "$prepared" >"$workdir/create.out" 2>"$workdir/create.err"; then
    emit "$tag" "$weights" "create" "SKIPPED" "ollama create failed: $(tr '\n' ' ' <"$workdir/create.err")"
    N_FAIL+=1
    continue
  fi
  if ! ollama show "$tag" --modelfile >"$showf" 2>"$workdir/show.err"; then
    emit "$tag" "$weights" "create" "SKIPPED" "ollama show failed after create"
    N_FAIL+=1
    continue
  fi
  verdict=$(classify "$expect" "$showf" "$match" "$flags" "$weights")
  kind=${verdict%%$'\t'*}
  why=${verdict#*$'\t'}
  if [[ $kind == SAME ]]; then
    emit "$tag" "$weights" "create" "IDENTICAL" "$why"
  else
    emit "$tag" "$weights" "create" "SAME-FAMILY" "$why"
  fi
done <"$MANIFEST"

echo "SUMMARY identical=$N_IDENTICAL same_family=$N_SAME skipped=$N_SKIP create_rows=$N_CREATE failures=$N_FAIL"
if [[ $N_FAIL -gt 0 ]]; then
  exit 1
fi
exit 0
