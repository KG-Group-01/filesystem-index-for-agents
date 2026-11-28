import json
import os
import re

# ================= 配置路径 =================
# 1. 你刚用 awk 或 shuf 抽出来的 10万条 Alpaca 格式原始数据
RAW_FILE = '/Users/oreo/Desktop/数据清洗/medical_100k.json' 

# 2. 你的 SFT 数据文件 (可以填入多个，支持 ShareGPT 或 Alpaca 格式)
SFT_FILES = [
    '/Users/oreo/Desktop/数据清洗/sft_medical_8k.jsonl'
]

# 3. 准备喂给 Data-Juicer 的中间文件
DJ_INPUT_FILE = '/Users/oreo/Desktop/数据清洗/dj_input.jsonl'
# ============================================

def normalize_text(text):
    if not text: return ""
    return re.sub(r'\s+', ' ', text.strip().lower())

def extract_sft_prompt(item):
    """提取 SFT 数据中的提问（兼容多种格式）"""
    if "instruction" in item:
        prompt = item.get("instruction", "")
        if item.get("input", ""): prompt += "\n" + item.get("input", "")
        return prompt
    elif "conversations" in item:
        for msg in item.get("conversations", []):
            if msg.get("from") == "human": return msg.get("value", "")
    return ""

# 1. 建立 SFT 免疫指纹库
sft_prompts = set()
for fpath in SFT_FILES:
    if not os.path.exists(fpath): continue
    print(f"⏳ 加载 SFT 数据: {fpath}")
    with open(fpath, 'r', encoding='utf-8') as f:
        for line in f:
            try:
                p = extract_sft_prompt(json.loads(line.strip()))
                if p: sft_prompts.add(normalize_text(p))
            except: continue
print(f"🛡️ SFT 防线建立完毕，共 {len(sft_prompts)} 条指纹。")

# 2. 读取原始数据，去重并重组格式
print(f"🚀 开始清洗并转换格式...")
kept = 0
dup = 0

with open(RAW_FILE, 'r', encoding='utf-8') as f_in, open(DJ_INPUT_FILE, 'w', encoding='utf-8') as f_out:
    for line in f_in:
        line = line.strip()
        if line in ("[", "]") or not line: continue
        if line.endswith(","): line = line[:-1]
            
        try:
            item = json.loads(line)
            # 组合 Alpaca 的提问
            prompt = item.get("instruction", "").strip()
            inp = item.get("input", "").strip()
            if inp:
                prompt += "\n" + inp
                
            if not prompt: continue
                
            # SFT 精确去重拦截
            if normalize_text(prompt) in sft_prompts:
                dup += 1
                continue
                
            # 💎 核心转换：
            # 1. Data-Juicer 默认对 "text" 字段进行复杂度评估
            # 2. 我们保留 "output" 作为 GRPO 后面需要的 ground_truth
            dj_item = {
                "text": prompt, 
                "ground_truth": item.get("output", ""),
                # 可选：保留原始结构以备不时之需
                "instruction": item.get("instruction", ""),
                "input": item.get("input", "")
            }
            
            f_out.write(json.dumps(dj_item, ensure_ascii=False) + "\n")
            kept += 1
        except json.JSONDecodeError:
            continue

print(f"\n✅ 转换完成！排除 SFT 重复 {dup} 条，保留 {kept} 条。")
print(f"📄 请将此文件投喂给 Data-Juicer: {DJ_INPUT_FILE}")