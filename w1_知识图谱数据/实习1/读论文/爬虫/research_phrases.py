import os
import re
from collections import Counter

# ==================== 配置区 ====================
# 之前保存所有会议标题的总目录
INPUT_ROOT_DIR = "title" 
# 输出结果的文件名
OUTPUT_FILE = "Agent_2025_Phrase_Analysis.txt"

# 停用词列表：过滤掉无意义的连接词
STOP_WORDS = {
    'a', 'an', 'the', 'of', 'in', 'on', 'with', 'for', 'to', 'and', 'or', 'is', 'are', 
    'by', 'at', 'from', 'as', 'into', 'towards', 'through', 'its', 'their', 'under',
    'based', 'using', 'via', 'system', 'approach', 'towards'
}

# ===============================================

def get_ngrams(text_list, n):
    """
    从文本列表中提取指定长度的短语（N-grams）
    """
    all_ngrams = []
    for text in text_list:
        # 清洗文本：只保留字母、数字和连字符，并统一转为小写
        words = re.sub(r'[^a-zA-Z0-9\s-]', '', text).lower().split()
        
        # 过滤掉处于短语开头或结尾的停用词，增加短语的含金量
        # 这里的逻辑是生成 n-gram 之后，如果短语的首尾是虚词则剔除
        ngrams = zip(*[words[i:] for i in range(n)])
        for gram in ngrams:
            if gram[0] not in STOP_WORDS and gram[-1] not in STOP_WORDS:
                all_ngrams.append(" ".join(gram))
    return all_ngrams

def analyze_phrases():
    all_titles = []
    
    # 1. 递归读取所有子文件夹中的 _titles.txt 文件
    print(f"[*] 正在从 {INPUT_ROOT_DIR} 加载数据...")
    if not os.path.exists(INPUT_ROOT_DIR):
        print(f"[!] 错误：找不到目录 {INPUT_ROOT_DIR}")
        return

    for root, dirs, files in os.walk(INPUT_ROOT_DIR):
        for file in files:
            if file.endswith("_titles.txt") or file.endswith(".txt"):
                file_path = os.path.join(root, file)
                with open(file_path, 'r', encoding='utf-8') as f:
                    # 每一行代表一个标题
                    lines = [line.strip() for line in f if line.strip()]
                    all_titles.extend(lines)

    if not all_titles:
        print("[!] 未发现有效论文标题。")
        return

    print(f"[*] 共加载 {len(all_titles)} 条论文标题。开始短语提取...")

    # 2. 提取双词（Bigrams）和三词（Trigrams）
    bigrams = get_ngrams(all_titles, 2)
    trigrams = get_ngrams(all_titles, 3)

    # 3. 统计频次
    bigram_counts = Counter(bigrams).most_common(50)
    trigram_counts = Counter(trigrams).most_common(50)

    # 4. 写入文件并打印
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("=== 2025 Agent 领域：Top 50 核心短语 (双词) ===\n")
        print("\n--- Top 20 双词短语 ---")
        for i, (gram, count) in enumerate(bigram_counts):
            line = f"{gram}: {count}"
            f.write(line + "\n")
            if i < 20: print(line)

        f.write("\n\n=== 2025 Agent 领域：Top 50 核心短语 (三词) ===\n")
        print("\n--- Top 20 三词短语 ---")
        for i, (gram, count) in enumerate(trigram_counts):
            line = f"{gram}: {count}"
            f.write(line + "\n")
            if i < 20: print(line)

    print(f"\n[√] 分析完成！详细结果已保存至: {OUTPUT_FILE}")

if __name__ == "__main__":
    analyze_phrases()