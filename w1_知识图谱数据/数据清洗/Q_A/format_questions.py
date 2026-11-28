import json
import re
import os
from openai import OpenAI

# 1. 配置你的阿里百炼 API Key
API_KEY = "sk-2b50171dc6b14e9e92122cad9166b2b3"

# 2. 初始化客户端
client = OpenAI(
    api_key=API_KEY,
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1"
)

input_file = "train.json"
output_file = "step1_standardized.jsonl"

# --- 新增：批处理控制参数 ---
# 本次运行你想处理多少条？(比如设为 5000，跑完它会自动停下)
BATCH_SIZE = 800

SYSTEM_PROMPT = """你是一名严格的病历录入员。请将患者的乱序提问重构为标准的临床病历格式。

【严格纪律】
1. 必须且只能输出指定的5个字段，绝对禁止输出“建议”、“诊断”、“分析”等任何额外内容！你是录入员，绝不能越权行使医生职能。
2. “核心问题”只能是患者本人的疑问（如：询问病因、询问挂什么科），绝对不能是你替医生拟定的检查或干预方案。
3. 若原提问中未提及某项信息，该字段严格填写“未知”。

【强制输出模板】（请严格原样输出以下字段名，不要加粗或多余符号）
性别：
年龄：
主诉：
病史简述：
核心问题："""

def standardize_question(original_question):
    try:
        response = client.chat.completions.create(
            model="deepseek-r1",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"原始提问：{original_question}"}
            ],
            temperature=0.3
        )
        
        raw_output = response.choices[0].message.content
        clean_output = re.sub(r'<think>.*?</think>', '', raw_output, flags=re.DOTALL).strip()
        return clean_output
    except Exception as e:
        print(f"API 调用失败: {e}")
        return None

def main():
    # --- 新增：断点续传逻辑 ---
    processed_count = 0
    if os.path.exists(output_file):
        with open(output_file, 'r', encoding='utf-8') as f:
            processed_count = sum(1 for _ in f)
    
    if processed_count > 0:
        print(f"🔄 检测到已处理 {processed_count} 条数据，将自动跳过并接着跑...")
    else:
        print("🚀 首次运行，从第 1 条开始处理...")

    # 注意：这里改成了 'a' (追加模式)，这样就不会覆盖以前跑出来的数据
    with open(input_file, 'r', encoding='utf-8') as infile, \
         open(output_file, 'a', encoding='utf-8') as outfile:
        
        current_line_idx = 0
        processed_in_this_run = 0
        
        for line in infile:
            current_line_idx += 1
            
            # 跳过已经处理过的行
            if current_line_idx <= processed_count:
                continue
                
            if not line.strip():
                continue
                
            data = json.loads(line)
            original_q = data.get("question", "")
            
            if not original_q:
                continue
                
            print(f"正在处理 第 {current_line_idx} 条: {original_q[:25]}...")
            
            formatted_q = standardize_question(original_q)
            
            if formatted_q:
                new_data = {
                    "standardized_question": formatted_q
                }
                outfile.write(json.dumps(new_data, ensure_ascii=False) + '\n')
                # 每写入一条，强制刷新到硬盘，防止程序意外崩溃导致数据丢失
                outfile.flush() 
                
                processed_in_this_run += 1
                print(f"✅ 第 {current_line_idx} 条成功写入！")
            else:
                print(f"❌ 第 {current_line_idx} 条失败跳过")
                
            # 达到设定的批次大小，安全退出
            if processed_in_this_run >= BATCH_SIZE:
                print(f"\n🎉 设定的批次大小 ({BATCH_SIZE}条) 已跑完！安全暂停。")
                print(f"总进度：{current_line_idx} / 38000 (约)")
                break

if __name__ == "__main__":
    main()