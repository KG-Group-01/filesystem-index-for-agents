import os
import jieba
from collections import Counter
import re

# ==================== 配置区 ====================
# 之前保存标题的总目录名
INPUT_ROOT_DIR = "title" 
# 输出统计结果的文件
OUTPUT_STAT_FILE = "Agent_2025_Word_Frequency.txt"

# 定义学术停用词（不需要统计的词）
STOPWORDS = {
    'a', 'an', 'the', 'of', 'in', 'on', 'with', 'for', 'to', 'and', 'or', 'is', 'are', 
    'based', 'towards', 'using', 'via', 'from', 'by', 'at', 'study', 'approach', 
    'framework', 'system', 'method', 'paper', 'analysis', 'evaluation', 'benchmark',
    'automated', 'effective', 'efficient', # 关键词本身也可以去掉，看热点分布
}
# ===============================================

def analyze_word_frequency():
    all_titles = ""
    
    # 1. 递归读取所有子文件夹下的 _titles.txt 文件
    print(f"[*] 正在从 {INPUT_ROOT_DIR} 汇总数据...")
    found_files = 0
    for root, dirs, files in os.walk(INPUT_ROOT_DIR):
        for file in files:
            if file.endswith("_titles.txt"):
                file_path = os.path.join(root, file)
                with open(file_path, 'r', encoding='utf-8') as f:
                    all_titles += f.read() + " "
                found_files += 1

    if not all_titles:
        print("[!] 未发现标题文件，请检查目录。")
        return

    print(f"[*] 已汇总 {found_files} 个文件。开始分词...")

    # 2. 清洗数据：只保留字母和数字（针对英文论文标题）
    all_titles = re.sub(r'[^a-zA-Z0-9\s]', ' ', all_titles)
    
    # 3. 分词 (英文标题建议使用 lower() 统一大小写)
    words = jieba.cut(all_titles.lower())
    
    # 4. 过滤停用词和短词
    filtered_words = [
        word for word in words 
        if word.strip() and word not in STOPWORDS and len(word) > 2
    ]

    # 5. 统计词频
    word_counts = Counter(filtered_words)
    top_50 = word_counts.most_common(50)

    # 6. 保存并打印结果
    print(f"\n[√] 2025 Agent 领域高频热词 Top 50:")
    with open(OUTPUT_STAT_FILE, "w", encoding="utf-8") as f_out:
        f_out.write("Word, Frequency\n")
        for word, count in top_50:
            result_line = f"{word}: {count}"
            print(result_line)
            f_out.write(result_line + "\n")

    print(f"\n[*] 详细统计已保存至: {OUTPUT_STAT_FILE}")

if __name__ == "__main__":
    analyze_word_frequency()