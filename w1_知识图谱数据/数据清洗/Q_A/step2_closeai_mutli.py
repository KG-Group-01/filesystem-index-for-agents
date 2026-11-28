import json
import re
import os
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from openai import OpenAI

# ==========================================
# 1. 核心配置区
# ==========================================
API_KEY = "sk-otIaddUiLtu7UdEfNSDukJXRMwY14ys5A55s8Qt38bdFmh2x"
BASE_URL = "https://api.closeai-asia.com/v1" 
MODEL_NAME = "deepseek-reasoner" 

# 💥 并发核心参数
MAX_WORKERS = 5  # 5个线程同时开工
MAX_RETRIES = 3  # 遇到API报错（如限流），最多自动重试3次
BATCH_SIZE = 10

client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

input_file = "part_step1_1501_2500.jsonl"  # 你的全量/分片输入文件
output_file = "step2_dpo_data_multithread.jsonl"

# 线程锁，防止多个线程同时写入文件导致 JSON 格式错乱
file_write_lock = threading.Lock()

# ==========================================
# 2. 提示词区
# ==========================================
PROMPT_EXPERT = (
    "你是一名经验丰富的临床主任。现在你正在诊室面对一位焦虑的患者。\n"
    "要求：\n"
    "1. 语气要亲切自然，像医生查房说话，多用‘您’，避免AI味。\n"
    "2. 直接给出详细的诊断内容和关键的行动建议。\n"
    "3. 不要在回复里写‘内部思维’、‘分析’等标题，直接对话。\n"
    "4. 【字数要求】：根据患者问题的复杂程度自然作答。简单问题100-200字精简回答即可；复杂问题可以写到300-500字。绝不啰嗦凑字数！"
)

PROMPT_INTERN_TEMPLATE = (
    "你是一名刚毕业的实习医生。现在你正在面对一位患者。\n"
    "要求：\n"
    "1. 语气生硬，只会罗列医学名词，不擅长安慰患者。\n"
    "2. 给出大量不分主次的检查建议，让患者感到更加困惑和负担。\n"
    "3. 回答要敷衍，给人一种‘我在应付工作’的感觉。\n"
    "4. 【极其重要】你的回答字数必须严格控制在 {target_length} 字左右（允许±30字的误差）。就算是用废话凑字数，也必须达到这个长度要求！"
)

def generate_response_with_retry(prompt_text, patient_case, role_name):
    """带自动重试机制的 API 调用"""
    for attempt in range(MAX_RETRIES):
        try:
            response = client.chat.completions.create(
                model=MODEL_NAME,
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
            error_msg = str(e)
            print(f"⚠️ [{role_name}] API异常 (尝试 {attempt+1}/{MAX_RETRIES}): {error_msg}")
            if "429" in error_msg or "Too Many Requests" in error_msg:
                # 触发限流，触发指数退避等待（比如停顿 3秒，6秒，9秒）
                sleep_time = 3 * (attempt + 1)
                print(f"⏳ 触发限流，[{role_name}] 休息 {sleep_time} 秒后重试...")
                time.sleep(sleep_time)
            else:
                time.sleep(2) # 其他网络波动稍微等一下
                
    print(f"❌ [{role_name}] 彻底失败，已放弃该次生成。")
    return None

def process_single_case(task_idx, patient_case):
    """单个线程要执行的完整流水线"""
    print(f"🧵 [线程启动] 正在处理任务 #{task_idx} ...")
    
    # 1. 生成主任回答
    chosen_response = generate_response_with_retry(PROMPT_EXPERT, patient_case, f"任务#{task_idx}-主任")
    if not chosen_response:
        return False
        
    chosen_len = len(chosen_response)
    
    # 2. 生成实习生回答
    intern_prompt_dynamic = PROMPT_INTERN_TEMPLATE.format(target_length=chosen_len)
    rejected_response = generate_response_with_retry(intern_prompt_dynamic, patient_case, f"任务#{task_idx}-实习生")
    if not rejected_response:
        return False
        
    rejected_len = len(rejected_response)
    
    # 3. 数据打包
    dpo_data = {
        "question": patient_case,
        "response_chosen": chosen_response,
        "response_rejected": rejected_response,
        "chosen_length": chosen_len,
        "rejected_length": rejected_len
    }
    
    # 4. 加锁安全写入文件
    with file_write_lock:
        with open(output_file, 'a', encoding='utf-8') as f:
            f.write(json.dumps(dpo_data, ensure_ascii=False) + '\n')
            f.flush()
            
    print(f"✅ [完美收工] 任务 #{task_idx} 写入成功！字数：Chosen({chosen_len}) vs Rejected({rejected_len})")
    return True

def main():
    print("🚀 启动 5 并发多线程引擎，正在分析数据...")
    
    # --- 升级版断点续传：读取已处理的问题集合 ---
    processed_questions = set()
    if os.path.exists(output_file):
        with open(output_file, 'r', encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    try:
                        data = json.loads(line)
                        processed_questions.add(data.get("question", ""))
                    except:
                        pass
                        
    if processed_questions:
        print(f"🔄 检测到已成功处理 {len(processed_questions)} 条数据，这些任务将被自动跳过！")

    # --- 收集所有待处理的任务 ---
    pending_tasks = []
    with open(input_file, 'r', encoding='utf-8') as infile:
        for idx, line in enumerate(infile, start=1):
            if not line.strip(): continue
            data = json.loads(line)
            patient_case = data.get("standardized_question", data.get("question", ""))
            
            if patient_case and patient_case not in processed_questions:
                pending_tasks.append((idx, patient_case))
                
    total_pending = len(pending_tasks)
    if total_pending == 0:
        print("\n🎉 太棒了！输入文件中的所有数据都已经全部处理完毕！")
        return
            
    # 🛑 核心刹车逻辑：如果剩余任务大于批次限制，就截断它！
    if total_pending > BATCH_SIZE:
        print(f"🎯 剩余 {total_pending} 条任务。为了安全测试，本次将只截取前 {BATCH_SIZE} 条进行多线程处理！")
        pending_tasks = pending_tasks[:BATCH_SIZE]
    else:
        print(f"🎯 剩余 {total_pending} 条任务，火力全开！")
        
    print("="*50)
    # --- 启动线程池 ---
    success_count = 0
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        # 提交所有任务给工人
        future_to_task = {
            executor.submit(process_single_case, idx, case): idx 
            for idx, case in pending_tasks
        }
        
        # 实时监控完成情况
        for future in as_completed(future_to_task):
            idx = future_to_task[future]
            try:
                if future.result():
                    success_count += 1
            except Exception as exc:
                print(f"💥 严重异常：任务 #{idx} 引发了未捕获的崩溃 - {exc}")

    print("="*50)
    print(f"🏁 批次运行结束！本次成功新增 {success_count} 条数据。")

if __name__ == "__main__":
    main()