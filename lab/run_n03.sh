#!/usr/bin/env bash
# Dev N03: cùng kịch bản cho thư mục lab và đĩa ngoại tuyến NETLINT.
set -euo pipefail
umask 077
cd "$(dirname -- "$0")"
media="$PWD"
if [[ -f netlint.tar.gz ]]; then
    # Dev N03: luôn giải nén sang thư mục mới, không ghi đè checkout trong VM.
    sha256sum -c SHA256SUMS
    dest=$(mktemp -d "${HOME:-/tmp}/Netlint-N03.XXXXXX")
    tar xzf netlint.tar.gz -C "$dest"
    # Dev N03: chỉ chạy đồng bộ trong phiên người dùng, tuyệt đối không sudo git.
    if [[ -f sync.sh && $EUID -ne 0 ]]; then
        bash "$media/sync.sh" "$dest" > "$dest/sync.log" 2>&1 || echo "SYNC ERROR. See $dest/sync.log"
        grep -E '^(SYNC |SEPARATE COPY)' "$dest/sync.log" || true
    fi
    cd "$dest/lab"
fi
test -f compose.yaml && test -f check_s1.py || exit 2
mkdir -p runs
logs=$(mktemp -d "$PWD/runs/n03.XXXXXX")
echo "Logs: $logs"
trap 'echo "N03 ERROR - inspect $logs" >&2' ERR

# Dev N03: chỉ nâng quyền cho Docker cục bộ và thao tác namespace. Không lưu mật khẩu.
admin=()
if (( EUID != 0 )); then
    sudo -v
    admin=(sudo)
fi
for cmd in docker nft nsenter ip sysctl; do
    "${admin[@]}" sh -c 'command -v "$1"' check "$cmd" >/dev/null
done
"${admin[@]}" python3 -c 'import yaml'
docker_local() {
    "${admin[@]}" docker --host unix:///var/run/docker.sock "$@"
}
docker_local info --format '{{.ServerVersion}}'
docker_local compose version
# Dev N03: kiểm tra cache theo digest, tránh thay thế tag khác đang dùng trên VM.
need_images=0
while read -r ref || [[ -n "$ref" ]]; do
    [[ -z "$ref" || "$ref" == \#* ]] && continue
    if ! docker_local image inspect "$ref" >/dev/null 2>&1; then
        need_images=1
    fi
    tag=${ref%@*}
    if docker_local image inspect "$tag" >/dev/null 2>&1; then
        docker_local image inspect "$tag" --format '{{json .RepoDigests}}' | grep -Fq "${ref#*@}" || {
            echo "N03 ERROR - existing tag differs: $tag" >&2
            exit 2
        }
    fi
done < images.txt
if (( need_images )) && [[ -f "$media/images.tar" ]]; then
    docker_local image load -i "$media/images.tar"
fi

# Dev N03: không recreate hay down, giữ dữ liệu PostgreSQL trong tmpfs của lab đang chạy.
docker_local compose -f compose.yaml up -d --no-recreate --pull never --wait --wait-timeout 60
for revision in b1 c1; do
    echo "Testing $revision ..."
    rc=0
    "${admin[@]}" python3 -B check_s1.py "$revision" >"$logs/$revision.json" 2>"$logs/$revision.log" || rc=$?
    echo "$revision exit=$rc"
    if [[ "$revision:$rc" != b1:0 && "$revision:$rc" != c1:1 ]]; then
        tail -n 5 "$logs/$revision.log" >&2
        exit 2
    fi
done
# Dev N03: mã 1 chỉ đạt kịch bản S1 khi T3 là lỗi duy nhất, sau đó baseline đạt lại 6/6.
python3 - "$logs" <<'PY'
import json, sys
from pathlib import Path
logs = Path(sys.argv[1])
for rev in ("b1", "c1"):
    rows = json.loads((logs / f"{rev}.json").read_text())["results"]
    failed = [r["id"] for r in rows if r["status"] != "PASS"]
    if len(rows) != 6 or failed != ([] if rev == "b1" else ["T3"]):
        raise SystemExit(f"Unexpected {rev} results")
    print(rev, " ".join(row["id"]+"="+row["actual"] for row in rows))
reset = [json.loads(line[6:]) for line in (logs / "c1.log").read_text().splitlines()
         if line.startswith("reset ")]
if [r["id"] for r in reset if r["status"] == "PASS"] != [f"T{i}" for i in range(1,7)]:
    raise SystemExit("Incomplete reset")
print("N03 PASS | baseline 6/6 | S1 only T3 failed | reset 6/6")
PY
