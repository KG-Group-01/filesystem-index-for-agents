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

input_file = "step1_standardized.jsonl"
output_file = "step2_dpo_data_balanced.jsonl"

BATCH_SIZE = 500

# 主任的 Prompt：我们给一个基础的字数范围区间
PROMPT_EXPERT = (
    "你是一名经验丰富的临床主任。现在你正在诊室面对一位焦虑的患者。\n"
    "要求：\n"
    "1. 语气要亲切自然，像医生查房说话，多用‘您’，避免AI味。\n"
    "2. 直接给出详细的诊断内容和关键的行动建议。\n"
    "3. 不要在回复里写‘内部思维’、‘分析’等标题，直接对话。\n"
    "4. 【字数要求】：根据患者问题的复杂程度自然作答。简单问题100-200字精简回答即可；复杂问题可以写到300-500字。绝不啰嗦凑字数！"
)

# 实习生的 Prompt：挖了一个 {target_length} 的坑，等会儿动态填入
PROMPT_INTERN_TEMPLATE = (
    "你是一名刚毕业的实习医生。现在你正在面对一位患者。\n"
    "要求：\n"
    "1. 语气生硬，只会罗列医学名词，不擅长安慰患者。\n"
    "2. 给出大量不分主次的检查建议，让患者感到更加困惑和负担。\n"
    "3. 回答要敷衍，给人一种‘我在应付工作’的感觉。\n"
    "4. 【极其重要】你的回答字数必须严格控制在 {target_length} 字左右（允许±30字的误差）。就算是用废话凑字数，也必须达到这个长度要求！"
)

def generate_response(prompt_text, patient_case):
    """通用调用函数，负责生成回答并清理 <think> 标签"""
    try:
        response = client.chat.completions.create(
            model="deepseek-r1",
            messages=[
                {"role": "system", "content": prompt_text},
                {"role": "user", "content": f"患者病历如下：\n{patient_case}"}
            ],
            temperature=0.6 
        )
        
        raw_output = response.choices[0].message.content
        clean_output = re.sub(r'<think>.*?</think>', '', raw_output, flags=re.DOTALL).strip()
        return clean_output
    except Exception as e:
        print(f"API 调用失败: {e}")
        return None

def main():
    processed_count = 0
    if os.path.exists(output_file):
        with open(output_file, 'r', encoding='utf-8') as f:
            processed_count = sum(1 for _ in f)
    
    if processed_count > 0:
        print(f"🔄 检测到已处理 {processed_count} 条数据，将自动跳过并接着跑...")

    with open(input_file, 'r', encoding='utf-8') as infile, \
         open(output_file, 'a', encoding='utf-8') as outfile:
        
        current_line_idx = 0
        processed_in_this_run = 0
        
        for line in infile:
            current_line_idx += 1
            if current_line_idx <= processed_count:
                continue
            if not line.strip():
                continue
                
            data = json.loads(line)
            patient_case = data.get("standardized_question", "")
            if not patient_case:
                continue
                
            print(f"正在处理 第 {current_line_idx} 条病历...")
            
            # 步骤 1：先生成主任回答
            print("   -> 正在生成临床主任回答 (Chosen)...")
            chosen_response = generate_response(PROMPT_EXPERT, patient_case)
            
            if chosen_response:
                # 步骤 2：获取主任回答的字数
                chosen_len = len(chosen_response)
                print(f"      主任回答已生成，字数：{chosen_len}字。")
                
                # 步骤 3：动态拼接实习生 Prompt，强行锁死字数
                print(f"   -> 正在生成字数约 {chosen_len} 字的实习生回答 (Rejected)...")
                intern_prompt_dynamic = PROMPT_INTERN_TEMPLATE.format(target_length=chosen_len)
                
                rejected_response = generate_response(intern_prompt_dynamic, patient_case)
                
                if rejected_response:
                    rejected_len = len(rejected_response)
                    print(f"      实习生回答已生成，字数：{rejected_len}字。")
                    
                    # 写入 JSONL
                    dpo_data = {
                        "question": patient_case,
                        "response_chosen": chosen_response,
                        "response_rejected": rejected_response,
                        # 可以顺便把字数存下来，方便你以后做数据分析和过滤
                        "chosen_length": chosen_len,
                        "rejected_length": rejected_len
                    }
                    outfile.write(json.dumps(dpo_data, ensure_ascii=False) + '\n')
                    outfile.flush()
                    
                    processed_in_this_run += 1
                    print(f"✅ 第 {current_line_idx} 条生成完毕！字数差：{abs(chosen_len - rejected_len)}字。\n" + "-"*40)
                else:
                    print(f"❌ 实习生回答生成失败，跳过。\n" + "-"*40)
            else:
                print(f"❌ 主任回答生成失败，跳过。\n" + "-"*40)
                
            if processed_in_this_run >= BATCH_SIZE:
                print(f"\n🎉 批次 ({BATCH_SIZE}条) 已跑完！安全暂停。")
                break

if __name__ == "__main__":
    main()