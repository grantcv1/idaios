#!/usr/bin/env bash
# Set up a language model of your own on this node, for ASK -MODEL local.
#
#   install/local-model.sh                 granite4.1:3b by IBM, for a node with 8 GB
#   install/local-model.sh granite4.1:8b   another model from ollama.com/library
#   install/local-model.sh --uninstall     takes out what this script set up, but not Ollama
#
# It installs Ollama from ollama.com, sets it up for a small node, fetches the
# model and tries it.  You can run it again at any time, also to get the newest
# Ollama.  HELP LOCAL explains the rest.
set -euo pipefail

MODEL="${1:-granite4.1:3b}"
CONF=/etc/systemd/system/ollama.service.d/idaios.conf
say() { printf '\n== %s\n' "$*"; }

case "$MODEL" in
-h|--help) sed -n '2,/^set -e/p' "$0" | sed 's/^# \{0,1\}//; /^set -e/d'; exit 0 ;;
--uninstall)
    sudo rm -f "$CONF"
    sudo systemctl daemon-reload
    sudo systemctl try-restart ollama
    echo "Ollama has its own settings again.  Its page for removing it: docs.ollama.com/linux"
    exit 0 ;;
-*) echo "local-model.sh: no option $MODEL" >&2; exit 2 ;;
esac

say "This node"
[ ! -r /etc/nv_tegra_release ] || head -1 /etc/nv_tegra_release
free -h | sed -n '1,2p'
df -h /usr | sed -n '1,2p'

say "Installing Ollama, the program that runs models"
curl -fsSL https://ollama.com/install.sh | sh
if [ -e /etc/nv_tegra_release ]; then
    echo "(If it warned about an unsupported JetPack: that is expected on JetPack 7."
    echo "The test at the end shows whether the GPU is used.)"
fi

# Ollama keeps old prompts in memory, up to 8 GB of them, in case one comes
# back.  A Jetson has 8 GB in all, shared with the model, and would run out.
# The conversation going on is kept without this.
say "Setting it up for a small node ($CONF)"
sudo mkdir -p "$(dirname "$CONF")"
{
    printf '# Written by IdaiOS, install/local-model.sh\n[Service]\nEnvironment="LLAMA_ARG_CACHE_RAM=0"\n'
    # The same context as ASK, so that the model isn't loaded again for it, and
    # patience for the first load, which takes minutes.
    printf 'Environment="OLLAMA_CONTEXT_LENGTH=16384"\nEnvironment="OLLAMA_KEEP_ALIVE=1h"\n'
    printf 'Environment="OLLAMA_LOAD_TIMEOUT=15m"\n'
    # There is room for one model: asking for another takes the first one out.
    printf 'Environment="OLLAMA_MAX_LOADED_MODELS=1"\n'
    # Ollama's GPU programs for an NVIDIA GPU are translated for the very GPU on
    # first use.  NVIDIA's driver keeps the result, if there is room for all of it.
    printf 'Environment="CUDA_CACHE_MAXSIZE=2147483648"\n'
    # A Jetson's GPU shares its memory, and Ollama leaves some such GPUs alone.
    [ ! -e /etc/nv_tegra_release ] || echo 'Environment="OLLAMA_IGPU_ENABLE=1"'
} | sudo tee "$CONF" >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable ollama
sudo systemctl restart ollama
for _ in $(seq 30); do ollama list >/dev/null 2>&1 && break; sleep 1; done

say "Fetching the model $MODEL"
ollama pull "$MODEL"

say "Trying it (the first time takes minutes: the GPU's programs are translated)"
ollama run --think=false --verbose "$MODEL" "Say hello in five words."

say "Loading it a second time, as after a restart"
ollama stop "$MODEL"
sleep 3
ollama run --think=false --verbose "$MODEL" "Say hello in five words."
ollama ps
if ollama ps | grep -q CPU; then
    echo
    echo "Some of it runs on the CPU, which is slow.  HELP LOCAL says what to look at."
fi
echo
echo "\"eval rate\" is how fast it writes, \"load duration\" how long you wait when"
echo "it isn't in memory.  Now, from any node:"
echo "  ask -local"
echo "  ask -model local which command deletes a file?"
