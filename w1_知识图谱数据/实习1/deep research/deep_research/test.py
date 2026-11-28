import os
import dashscope
from dotenv import load_dotenv
from datetime import datetime

# 加载 .env 文件中的 API Key
load_dotenv()

def save_to_markdown(content, topic):
    """将生成的深度研究报告保存为 Markdown 文件"""
    safe_topic = topic.replace(" ", "_").replace("/", "_")
    filename = f"Research_{safe_topic}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    with open(filename, "w", encoding="utf-8") as f:
        f.write(f"# 深度研究报告: {topic}\n\n")
        f.write(content)
    print(f"\n\n\033[92m[系统提示] 报告已成功保存至: {filename}\033[0m")

def run_deep_research():
    api_key = os.getenv('DASHSCOPE_API_KEY')
    model_name = "qwen-deep-research"
    
    if not api_key:
        print("\033[91m错误：未找到 DASHSCOPE_API_KEY，请检查 .env 文件。\033[0m")
        return

    # --- 第一步：获取模型建议 ---
    print("--- 正在获取模型建议（第一阶段）---\n")
    messages = [{'role': 'user', 'content': '研究一下人工智能在教育中的应用'}]
    
    responses = dashscope.Generation.call(
        api_key=api_key,
        model=model_name,
        messages=messages,
        stream=True,
        incremental_output=True, # 开启增量输出
        request_timeout=300
    )

    step1_content = ""
    for response in responses:
        if response.status_code != 200:
            print(f"\nAPI 错误: {response.code} - {response.message}")
            return
            
        # 增量模式下，直接打印返回的片段即可
        chunk = response.output.choices[0].message.content if response.output.choices else ""
        if chunk:
            print(chunk, end='', flush=True)
            step1_content += chunk

    # --- 第二步：正式深度研究 ---
    print("\n\n--- 正在启动深度研究（正在联网检索，请耐心等待）---\n")
    
    user_answer = "我主要关注个性化学习和智能评估这两个方面"
    messages = [
        {'role': 'user', 'content': '研究一下人工智能在教育中的应用'},
        {'role': 'assistant', 'content': step1_content},
        {'role': 'user', 'content': user_answer}
    ]

    responses = dashscope.Generation.call(
        api_key=api_key,
        model=model_name,
        messages=messages,
        stream=True,
        incremental_output=True,
        request_timeout=900 # 深度研究极其耗时，给足15分钟
    )

    full_report = ""
    print("\033[94m[模型正在深度搜索与思考...]\033[0m")

    for response in responses:
        if response.status_code != 200:
            print(f"\n\033[91mAPI 错误: {response.code} - {response.message}\033[0m")
            break

        if hasattr(response, 'output') and response.output:
            # 1. 尝试提取“思考过程”
            choices = response.output.get('choices')
            if choices:
                message = choices[0].get('message', {})
                
                # 打印思考内容（灰色）
                reasoning = message.get('reasoning_content', '')
                if reasoning:
                    print(f"\033[90m{reasoning}\033[0m", end='', flush=True)
                
                # 打印并累积正式内容
                content = message.get('content', '')
                if content:
                    print(content, end='', flush=True)
                    full_report += content
            else:
                # 处理某些没有 choices 但可能有状态信息的包
                pass

    # --- 第三步：自动保存 ---
    if full_report.strip():
        save_to_markdown(full_report, "AI教育应用研究报告")
    else:
        print("\n\033[91m[警告] 模型未能返回有效报告。原因可能是：")
        print("1. 账户余额不足（Deep Research 模型单次调用较贵）")
        print("2. 联网搜索超时或该课题未触发深度研究逻辑")
        print("3. 网络长连接被代理软件掐断\033[0m")

if __name__ == "__main__":
    run_deep_research()