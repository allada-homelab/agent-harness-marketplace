#!/usr/bin/env bash
# Build and runtime smoke-test the standalone Dockerfiles in
# skills/containers-best-practices/examples/ against minimal temporary fixtures.
#
# Usage:
#   ./modules/best-practices/tools/verify-container-examples.sh [--check-only] [name...]
#
# Examples:
#   ./modules/best-practices/tools/verify-container-examples.sh --check-only
#   ./modules/best-practices/tools/verify-container-examples.sh cli-tools go
#   ./modules/best-practices/tools/verify-container-examples.sh
set -euo pipefail

MOD_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EX="$MOD_DIR/skills/containers-best-practices/examples"

ALL_EXAMPLES=(
  python-uv
  python-uv-native
  python-pip
  cli-tools
  node-ts-npm
  bun-ts
  react-spa-nginx
  go
  rust
  polyglot-python-react
  polyglot-go-react
)

CHECK_ONLY=0
TARGETS=()
for arg in "$@"; do
  case "$arg" in
    --check-only) CHECK_ONLY=1 ;;
    -h|--help)
      sed -n '2,12p' "${BASH_SOURCE[0]}"
      exit 0
      ;;
    *) TARGETS+=("${arg%.Dockerfile}") ;;
  esac
done

if [[ ${#TARGETS[@]} -eq 0 ]]; then
  TARGETS=("${ALL_EXAMPLES[@]}")
fi

echo "=== Running docker buildx build --check ==="
for name in "${TARGETS[@]}"; do
  df="$EX/$name.Dockerfile"
  test -f "$df" || { echo "Unknown example: $name" >&2; exit 2; }
  echo "  [check] $name.Dockerfile"
  docker buildx build --check -f "$df" "$EX" >/dev/null
done

if [[ "$CHECK_ONLY" -eq 1 ]]; then
  echo "All requested --check validations passed."
  exit 0
fi

TMP="$(mktemp -d "${TMPDIR:-/tmp}/verify-container-examples.XXXXXX")"
IMAGES=()
CONTAINERS=()
cleanup() { # ${a[@]+…}: to bash 3.2, the one of macOS, an empty array is unset
  for c in ${CONTAINERS[@]+"${CONTAINERS[@]}"}; do docker rm -f "$c" >/dev/null 2>&1 || true; done
  for i in ${IMAGES[@]+"${IMAGES[@]}"}; do docker rmi -f "$i" >/dev/null 2>&1 || true; done
  rm -rf "$TMP"
}
trap cleanup EXIT

# Extract pinned base digests from the examples so fixture lockfile generators
# stay in sync with the Dockerfiles.
extract_image() {
  local file=$1 pattern=$2
  grep -Eo "${pattern}@sha256:[0-9a-f]{64}" "$file" | head -n1
}

NODE_IMG="$(extract_image "$EX/node-ts-npm.Dockerfile" 'node:24-trixie-slim')"
BUN_IMG="$(extract_image "$EX/bun-ts.Dockerfile" 'oven/bun:1-slim')"
GO_IMG="$(extract_image "$EX/go.Dockerfile" 'golang:1\.26-trixie')"
RUST_IMG="$(extract_image "$EX/rust.Dockerfile" 'lukemathwalker/cargo-chef:[^[:space:]@]+')"

ensure_py_uv_fixture() {
  [[ -d "$TMP/py-uv" ]] && return 0
  mkdir -p "$TMP/py-uv/src/myapp"
  cp "$EX/.dockerignore" "$TMP/py-uv/.dockerignore"
  printf '# myapp\n' > "$TMP/py-uv/README.md"
  cat > "$TMP/py-uv/pyproject.toml" <<'EOF'
[project]
name = "myapp"
version = "0.1.0"
description = "Fixture app"
readme = "README.md"
requires-python = ">=3.13"
dependencies = []

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/myapp"]
EOF
  touch "$TMP/py-uv/src/myapp/__init__.py"
  cat > "$TMP/py-uv/src/myapp/__main__.py" <<'EOF'
import os, pathlib
from http.server import BaseHTTPRequestHandler, HTTPServer

STATIC_DIR = os.environ.get("STATIC_DIR", "")

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/healthz":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok\n")
            return
        if self.path == "/" and STATIC_DIR:
            p = pathlib.Path(STATIC_DIR) / "index.html"
            if p.exists():
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(p.read_bytes())
                return
        self.send_response(404)
        self.end_headers()
    def log_message(self, *args):
        pass

if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
EOF
  (cd "$TMP/py-uv" && uv lock >/dev/null)
}

ensure_frontend_fixture() {
  [[ -d "$TMP/frontend" ]] && return 0
  mkdir -p "$TMP/frontend/public" "$TMP/frontend/src"
  cp "$EX/.dockerignore" "$TMP/frontend/.dockerignore"
  cat > "$TMP/frontend/package.json" <<'EOF'
{
  "name": "react-spa-fixture",
  "version": "1.0.0",
  "type": "module",
  "scripts": { "build": "vite build" },
  "devDependencies": { "vite": "6.3.5" }
}
EOF
  cat > "$TMP/frontend/tsconfig.json" <<'EOF'
{ "compilerOptions": { "target": "ES2022", "module": "ESNext" } }
EOF
  cat > "$TMP/frontend/vite.config.ts" <<'EOF'
import { defineConfig } from "vite";
export default defineConfig({});
EOF
  cat > "$TMP/frontend/index.html" <<'EOF'
<!doctype html>
<html><head><title>Fixture SPA</title></head>
<body><div id="root">hello-spa</div><script type="module" src="/src/main.ts"></script></body></html>
EOF
  printf 'icon\n' > "$TMP/frontend/public/favicon.ico"
  cat > "$TMP/frontend/src/main.ts" <<'EOF'
console.log("loaded", import.meta.env.VITE_API_URL);
EOF
  docker run --rm --user "$(id -u):$(id -g)" -v "$TMP/frontend:/work" -w /work \
    -e HOME=/tmp "$NODE_IMG" npm install --package-lock-only --no-audit --no-fund >/dev/null
}

ensure_go_fixture() {
  [[ -d "$TMP/go-app" ]] && return 0
  mkdir -p "$TMP/go-app/cmd/app" "$TMP/go-app/internal/app"
  cp "$EX/.dockerignore" "$TMP/go-app/.dockerignore"
  cat > "$TMP/go-app/go.mod" <<'EOF'
module example.com/fixture

go 1.26

require golang.org/x/text v0.24.0
EOF
  cat > "$TMP/go-app/internal/app/app.go" <<'EOF'
package app

import (
	"fmt"
	"net/http"
	"os"
	"path/filepath"

	"golang.org/x/text/cases"
	"golang.org/x/text/language"
)

func Handler() http.Handler {
	mux := http.NewServeMux()
	caser := cases.Title(language.English)
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintf(w, "%s\n", caser.String("ok"))
	})
	if staticDir := os.Getenv("STATIC_DIR"); staticDir != "" {
		mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
			http.ServeFile(w, r, filepath.Join(staticDir, "index.html"))
		})
	}
	return mux
}
EOF
  cat > "$TMP/go-app/cmd/app/main.go" <<'EOF'
package main

import (
	"flag"
	"fmt"
	"net/http"
	"os"
	"time"

	"example.com/fixture/internal/app"
)

func main() {
	hc := flag.Bool("healthcheck", false, "run healthcheck")
	flag.Parse()
	if *hc {
		c := &http.Client{Timeout: 2 * time.Second}
		resp, err := c.Get("http://127.0.0.1:8080/healthz")
		if err != nil || resp.StatusCode != 200 {
			os.Exit(1)
		}
		fmt.Println("healthcheck-ok")
		os.Exit(0)
	}
	if err := http.ListenAndServe(":8080", app.Handler()); err != nil {
		os.Exit(1)
	}
}
EOF
  docker run --rm --user "$(id -u):$(id -g)" -v "$TMP/go-app:/src" -w /src \
    -e HOME=/tmp -e GOCACHE=/tmp/go-build -e GOMODCACHE=/tmp/gomod \
    "$GO_IMG" go mod tidy >/dev/null
}

check_py_http() {
  local tag=$1
  local cname="verify-${tag//[:\/]/-}-$$"
  CONTAINERS+=("$cname")
  docker run -d --name "$cname" --read-only --tmpfs /tmp "$tag" >/dev/null
  sleep 1
  test "$(docker exec "$cname" id -u):$(docker exec "$cname" id -g)" = "10001:10001"
  docker exec "$cname" python -c "import urllib.request; r=urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2); assert r.status==200"
  docker rm -f "$cname" >/dev/null
}

verify_python_uv() {
  ensure_py_uv_fixture
  IMAGES+=("verify-py-uv:test")
  docker buildx build --load -f "$EX/python-uv.Dockerfile" -t verify-py-uv:test "$TMP/py-uv" >/dev/null
  check_py_http verify-py-uv:test
  echo "  [PASS] python-uv.Dockerfile"
}

verify_python_uv_native() {
  ensure_py_uv_fixture
  IMAGES+=("verify-py-uv-native:test")
  docker buildx build --load -f "$EX/python-uv-native.Dockerfile" -t verify-py-uv-native:test "$TMP/py-uv" >/dev/null
  check_py_http verify-py-uv-native:test
  docker run --rm verify-py-uv-native:test sh -c 'dpkg -s libpq5 >/dev/null && ! command -v gcc >/dev/null'
  echo "  [PASS] python-uv-native.Dockerfile"
}

verify_python_pip() {
  ensure_py_uv_fixture
  cp -r "$TMP/py-uv" "$TMP/py-pip"
  rm -f "$TMP/py-pip/uv.lock"
  printf 'typing-extensions==4.12.2\n' > "$TMP/py-pip/requirements.in"
  (cd "$TMP/py-pip" && uv pip compile requirements.in --generate-hashes -o requirements.txt >/dev/null)
  IMAGES+=("verify-py-pip:test")
  docker buildx build --load -f "$EX/python-pip.Dockerfile" -t verify-py-pip:test "$TMP/py-pip" >/dev/null
  check_py_http verify-py-pip:test
  docker run --rm verify-py-pip:test python -c "import typing_extensions"
  docker run --rm verify-py-pip:test sh -c 'test ! -e /opt/venv/bin/pip'
  echo "  [PASS] python-pip.Dockerfile"
}

verify_cli_tools() {
  ensure_py_uv_fixture
  IMAGES+=("verify-cli-dev:test" "verify-cli-prod:test")
  docker buildx build --load --target dev -f "$EX/cli-tools.Dockerfile" -t verify-cli-dev:test "$TMP/py-uv" >/dev/null
  docker run --rm verify-cli-dev:test bash -c '
    set -euo pipefail
    test "$(id -u):$(id -g)" = "10001:10001"
    ruff --version >/dev/null
    mypy --version >/dev/null
    yq --version >/dev/null
    uv --version >/dev/null
    git --version >/dev/null
    out="$(uv tool list 2>&1)"
    ! printf "%s\n" "$out" | grep -iq "warning:"
    printf "%s\n" "$out" | grep -q "^ruff "
    printf "%s\n" "$out" | grep -q "^mypy "
    test "$(stat -c %u:%g /opt/uv-tools)" = "10001:10001"
    test "$(stat -c %u:%g /opt/uv-bin)" = "10001:10001"
  '
  docker buildx build --load --target prod -f "$EX/cli-tools.Dockerfile" -t verify-cli-prod:test "$TMP/py-uv" >/dev/null
  check_py_http verify-cli-prod:test
  docker run --rm verify-cli-prod:test sh -c '! command -v ruff >/dev/null && ! command -v uv >/dev/null && ! command -v yq >/dev/null'
  echo "  [PASS] cli-tools.Dockerfile (dev + prod)"
}

verify_node_ts_npm() {
  mkdir -p "$TMP/node-ts/src"
  cp "$EX/.dockerignore" "$TMP/node-ts/.dockerignore"
  cat > "$TMP/node-ts/package.json" <<'EOF'
{
  "name": "node-fixture",
  "version": "1.0.0",
  "type": "module",
  "scripts": { "build": "tsc" },
  "dependencies": { "picocolors": "1.1.1" },
  "devDependencies": { "@types/node": "22.15.3", "typescript": "5.8.3" }
}
EOF
  cat > "$TMP/node-ts/tsconfig.json" <<'EOF'
{
  "compilerOptions": {
    "target": "ES2022",
    "module": "NodeNext",
    "moduleResolution": "NodeNext",
    "outDir": "dist",
    "rootDir": "src",
    "strict": true,
    "skipLibCheck": true
  },
  "include": ["src"]
}
EOF
  cat > "$TMP/node-ts/src/index.ts" <<'EOF'
import http from "node:http";
import pc from "picocolors";
http.createServer((req, res) => {
  if (req.url === "/healthz") { res.writeHead(200); res.end(`${pc.green("ok")}\n`); return; }
  res.writeHead(404); res.end();
}).listen(3000, "0.0.0.0");
EOF
  docker run --rm --user "$(id -u):$(id -g)" -v "$TMP/node-ts:/work" -w /work \
    -e HOME=/tmp "$NODE_IMG" npm install --package-lock-only --no-audit --no-fund >/dev/null
  IMAGES+=("verify-node-ts:test")
  docker buildx build --load -f "$EX/node-ts-npm.Dockerfile" -t verify-node-ts:test "$TMP/node-ts" >/dev/null
  local cname="verify-node-ts-$$"
  CONTAINERS+=("$cname")
  docker run -d --name "$cname" --read-only --tmpfs /tmp verify-node-ts:test >/dev/null
  sleep 1
  test "$(docker exec "$cname" id -u):$(docker exec "$cname" id -g)" = "10001:10001"
  docker exec "$cname" node -e "fetch('http://127.0.0.1:3000/healthz').then(r => process.exit(r.ok ? 0 : 1))"
  docker exec "$cname" sh -c 'test ! -d /app/node_modules/typescript'
  docker rm -f "$cname" >/dev/null
  echo "  [PASS] node-ts-npm.Dockerfile"
}

verify_bun_ts() {
  mkdir -p "$TMP/bun-ts/src"
  cp "$EX/.dockerignore" "$TMP/bun-ts/.dockerignore"
  cat > "$TMP/bun-ts/package.json" <<'EOF'
{
  "name": "bun-fixture",
  "version": "1.0.0",
  "type": "module",
  "dependencies": { "picocolors": "1.1.1" }
}
EOF
  cat > "$TMP/bun-ts/tsconfig.json" <<'EOF'
{ "compilerOptions": { "target": "ESNext", "module": "ESNext", "strict": true } }
EOF
  cat > "$TMP/bun-ts/src/index.ts" <<'EOF'
import pc from "picocolors";
Bun.serve({
  hostname: "0.0.0.0",
  port: 3000,
  fetch(req) {
    return new URL(req.url).pathname === "/healthz"
      ? new Response(`${pc.green("ok")}\n`)
      : new Response("not found", { status: 404 });
  },
});
EOF
  docker run --rm --user "$(id -u):$(id -g)" -v "$TMP/bun-ts:/work" -w /work \
    -e HOME=/tmp "$BUN_IMG" bun install --lockfile-only >/dev/null
  IMAGES+=("verify-bun-ts:test")
  docker buildx build --load -f "$EX/bun-ts.Dockerfile" -t verify-bun-ts:test "$TMP/bun-ts" >/dev/null
  local cname="verify-bun-ts-$$"
  CONTAINERS+=("$cname")
  docker run -d --name "$cname" --read-only --tmpfs /tmp verify-bun-ts:test >/dev/null
  sleep 1
  test "$(docker exec "$cname" id -u):$(docker exec "$cname" id -g)" = "1000:1000"
  docker exec "$cname" bun -e "fetch('http://127.0.0.1:3000/healthz').then(r => process.exit(r.ok ? 0 : 1))"
  docker exec "$cname" sh -c 'test ! -e /app/node_modules'
  docker rm -f "$cname" >/dev/null
  echo "  [PASS] bun-ts.Dockerfile"
}

verify_react_spa_nginx() {
  ensure_frontend_fixture
  IMAGES+=("verify-react-spa:test")
  docker buildx build --load --build-arg VITE_API_URL=https://api.example.test \
    -f "$EX/react-spa-nginx.Dockerfile" -t verify-react-spa:test "$TMP/frontend" >/dev/null
  local cname="verify-react-spa-$$"
  CONTAINERS+=("$cname")
  docker run -d --name "$cname" --read-only --tmpfs /tmp verify-react-spa:test >/dev/null
  sleep 1
  test "$(docker exec "$cname" id -u):$(docker exec "$cname" id -g)" = "101:101"
  test "$(docker exec "$cname" wget -q -O - http://127.0.0.1:8080/__healthz)" = "ok"
  local hdr spa asset ahdr
  hdr="$(docker exec "$cname" wget -S -O /dev/null http://127.0.0.1:8080/ 2>&1)"
  printf '%s\n' "$hdr" | grep -iq 'Cache-Control: no-cache'
  spa="$(docker exec "$cname" wget -q -O - http://127.0.0.1:8080/nested/spa/route)"
  printf '%s\n' "$spa" | grep -q 'hello-spa'
  asset="$(docker exec "$cname" sh -c 'ls /usr/share/nginx/html/assets/*.js | head -n1 | xargs basename')"
  ahdr="$(docker exec "$cname" wget -S -O /dev/null "http://127.0.0.1:8080/assets/$asset" 2>&1)"
  printf '%s\n' "$ahdr" | grep -iq 'immutable'
  test "$(docker image inspect --format '{{.Config.StopSignal}}' verify-react-spa:test)" = "SIGQUIT"
  docker rm -f "$cname" >/dev/null
  echo "  [PASS] react-spa-nginx.Dockerfile"
}

verify_go() {
  ensure_go_fixture
  IMAGES+=("verify-go:test")
  docker buildx build --load -f "$EX/go.Dockerfile" -t verify-go:test "$TMP/go-app" >/dev/null
  local cname="verify-go-$$"
  CONTAINERS+=("$cname")
  docker run -d --name "$cname" --read-only verify-go:test >/dev/null
  sleep 1
  test "$(docker image inspect --format '{{.Config.User}}' verify-go:test)" = "65532:65532"
  test "$(docker exec "$cname" /usr/local/bin/app -healthcheck)" = "healthcheck-ok"
  docker rm -f "$cname" >/dev/null
  echo "  [PASS] go.Dockerfile"
}

verify_rust() {
  mkdir -p "$TMP/rust-app/src"
  cp "$EX/.dockerignore" "$TMP/rust-app/.dockerignore"
  cat > "$TMP/rust-app/Cargo.toml" <<'EOF'
[package]
name = "app"
version = "0.1.0"
edition = "2021"

[dependencies]
EOF
  cat > "$TMP/rust-app/src/main.rs" <<'EOF'
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};

fn main() {
    if std::env::args().any(|a| a == "--healthcheck") {
        let mut s = TcpStream::connect("127.0.0.1:8080").expect("connect failed");
        s.write_all(b"GET /healthz HTTP/1.1\r\nHost: localhost\r\n\r\n").unwrap();
        let mut buf = [0u8; 64];
        let n = s.read(&mut buf).unwrap();
        assert!(String::from_utf8_lossy(&buf[..n]).contains("200 OK"));
        println!("rust-healthcheck-ok");
        return;
    }
    let listener = TcpListener::bind("0.0.0.0:8080").unwrap();
    for mut s in listener.incoming().flatten() {
        let mut buf = [0u8; 256];
        let _ = s.read(&mut buf);
        let _ = s.write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nok\n");
    }
}
EOF
  docker run --rm --user "$(id -u):$(id -g)" -v "$TMP/rust-app:/app" -w /app \
    -e HOME=/tmp -e CARGO_HOME=/tmp/cargo "$RUST_IMG" cargo generate-lockfile >/dev/null
  IMAGES+=("verify-rust:test")
  docker buildx build --load -f "$EX/rust.Dockerfile" -t verify-rust:test "$TMP/rust-app" >/dev/null
  local cname="verify-rust-$$"
  CONTAINERS+=("$cname")
  docker run -d --name "$cname" --read-only verify-rust:test >/dev/null
  sleep 1
  test "$(docker image inspect --format '{{.Config.User}}' verify-rust:test)" = "65532:65532"
  test "$(docker exec "$cname" /usr/local/bin/app --healthcheck)" = "rust-healthcheck-ok"
  docker rm -f "$cname" >/dev/null
  echo "  [PASS] rust.Dockerfile"
}

verify_polyglot_python_react() {
  ensure_py_uv_fixture
  ensure_frontend_fixture
  mkdir -p "$TMP/poly-py"
  cp "$EX/.dockerignore" "$TMP/poly-py/.dockerignore"
  cp -r "$TMP/frontend" "$TMP/poly-py/frontend"
  cp -r "$TMP/py-uv" "$TMP/poly-py/backend"
  IMAGES+=("verify-poly-py:test")
  docker buildx build --load -f "$EX/polyglot-python-react.Dockerfile" -t verify-poly-py:test "$TMP/poly-py" >/dev/null
  local cname="verify-poly-py-$$"
  CONTAINERS+=("$cname")
  docker run -d --name "$cname" --read-only --tmpfs /tmp verify-poly-py:test >/dev/null
  sleep 1
  test "$(docker exec "$cname" id -u):$(docker exec "$cname" id -g)" = "10001:10001"
  docker exec "$cname" python -c "
import urllib.request
assert urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).read().strip() == b'ok'
assert 'hello-spa' in urllib.request.urlopen('http://127.0.0.1:8000/', timeout=2).read().decode()
"
  docker rm -f "$cname" >/dev/null
  echo "  [PASS] polyglot-python-react.Dockerfile"
}

verify_polyglot_go_react() {
  ensure_go_fixture
  ensure_frontend_fixture
  mkdir -p "$TMP/poly-go"
  cp "$EX/.dockerignore" "$TMP/poly-go/.dockerignore"
  cp -r "$TMP/frontend" "$TMP/poly-go/frontend"
  cp -r "$TMP/go-app" "$TMP/poly-go/backend"
  IMAGES+=("verify-poly-go:test")
  docker buildx build --load -f "$EX/polyglot-go-react.Dockerfile" -t verify-poly-go:test "$TMP/poly-go" >/dev/null
  local cname="verify-poly-go-$$"
  CONTAINERS+=("$cname")
  docker run -d --name "$cname" --read-only -p 127.0.0.1::8080 verify-poly-go:test >/dev/null
  sleep 1
  local port
  port="$(docker port "$cname" 8080/tcp | head -n1 | awk -F: '{print $NF}')"
  test "$(docker exec "$cname" /usr/local/bin/app -healthcheck)" = "healthcheck-ok"
  curl -fsS "http://127.0.0.1:$port/" | grep -q 'hello-spa'
  docker rm -f "$cname" >/dev/null
  echo "  [PASS] polyglot-go-react.Dockerfile"
}

echo "=== Running live fixture build + runtime smoke checks ==="
for name in "${TARGETS[@]}"; do
  "verify_${name//-/_}"
done
echo "All ${#TARGETS[@]} container example(s) built and passed runtime checks."
