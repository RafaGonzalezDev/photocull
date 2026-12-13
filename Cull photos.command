#!/bin/bash
# PhotoCull for macOS: double-click to run. Installs what is missing the first time.
# Needs no Xcode or developer tools: Python comes from uv, Codex as OpenAI's ready-made package.
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$HOME/.npm-global/bin:$PATH"
fail() { echo; echo "Setup stopped. Take a screenshot of this window and send it to Claude."; read -r -p "Press Enter to close"; exit 1; }

if [ ! -x .venv/bin/python ]; then
  echo "Setting up Python, first time only (about 50 MB)..."
  case "$(uname -m)" in arm64) arch=aarch64 ;; *) arch=x86_64 ;; esac
  if ! command -v uv >/dev/null 2>&1; then
    tmp="$(mktemp -d)"
    curl -fLsS "https://github.com/astral-sh/uv/releases/latest/download/uv-$arch-apple-darwin.tar.gz" -o "$tmp/uv.tgz" \
      && tar -xzf "$tmp/uv.tgz" -C "$tmp" || fail
    mkdir -p "$HOME/.local/bin" && mv "$(find "$tmp" -type f -name uv | head -1)" "$HOME/.local/bin/uv" || fail
    chmod +x "$HOME/.local/bin/uv"; rm -rf "$tmp"
  fi
  uv venv --quiet --python 3.12 .venv && uv pip install --quiet --python .venv/bin/python -r requirements.txt || fail
fi

# Codex: the full package from OpenAI (the program plus its helper tools), in ~/.local/share.
PKG="$HOME/.local/share/codex-package"
if ! command -v codex >/dev/null 2>&1 || { [ "$(command -v codex)" = "$HOME/.local/bin/codex" ] && [ ! -x "$PKG/bin/codex-code-mode-host" ]; }; then
  echo "Installing Codex, first time only (about 170 MB)..."
  case "$(uname -m)" in arm64) arch=aarch64 ;; *) arch=x86_64 ;; esac
  tmp="$(mktemp -d)"
  curl -fLsS "https://github.com/openai/codex/releases/latest/download/codex-package-$arch-apple-darwin.tar.gz" -o "$tmp/codex.tgz" || fail
  rm -rf "$PKG" && mkdir -p "$PKG" "$HOME/.local/bin" && tar -xzf "$tmp/codex.tgz" -C "$PKG" || fail
  rm -rf "$tmp"
  printf '#!/bin/bash\nexec "%s/bin/codex" "$@"\n' "$PKG" > "$HOME/.local/bin/codex"
  chmod +x "$HOME/.local/bin/codex"
  command -v codex >/dev/null 2>&1 || fail
fi

if [ ! -f .signed_in ]; then
  echo "Sign in with your ChatGPT account in the browser window that opens."
  codex login && echo ok > .signed_in || fail
fi

.venv/bin/python cull.py go "$@"
echo
read -r -p "Press Enter to close"
