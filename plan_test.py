import json, urllib.request, time, sys
B = "http://127.0.0.1:8188"
SYS = open(sys.argv[1]).read()
brief = sys.argv[2]
g = {
 "1": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3.5_9b_flux3_prompt_upsampler_bf16.safetensors", "type": "flux3", "device": "default"}},
 "2": {"class_type": "PrimitiveStringMultiline", "inputs": {"value": SYS}},
 "3": {"class_type": "TextGenerateV2", "inputs": {"clip": ["1", 0], "prompt": brief, "max_length": 1500,
        "sampling_mode": "on", "sampling_mode.temperature": 0.7, "sampling_mode.top_k": 64, "sampling_mode.top_p": 0.95,
        "sampling_mode.min_p": 0.05, "sampling_mode.repetition_penalty": 1.05, "sampling_mode.presence_penalty": 0.0, "sampling_mode.seed": 1,
        "thinking": False, "use_default_template": True, "system_prompt": ["2", 0]}},
 "4": {"class_type": "PreviewAny", "inputs": {"source": ["3", 0]}},
}
r = urllib.request.Request(B + "/prompt", data=json.dumps({"prompt": g}).encode(), headers={"Content-Type": "application/json"})
try: pid = json.load(urllib.request.urlopen(r))["prompt_id"]
except urllib.error.HTTPError as e: print(e.read().decode()[:1500]); sys.exit(1)
t = time.time()
while True:
    h = json.load(urllib.request.urlopen(B + "/history/" + pid))
    if pid in h: break
    time.sleep(2)
print("seconds", round(time.time() - t), h[pid]["status"].get("status_str"))
print(json.dumps(h[pid]["outputs"])[:3000])
