import os
import re
import requests
from bs4 import BeautifulSoup
import time

# ==================== 配置区 ====================
# 会议列表（对应您图片中圈出的名称）
CONFERENCES = [
    "COLM 2025", "IJCAI 2025", "CoRL 2025", "ACML 2025", 
    "AI4X 2025", "COLT 2025", "UAI 2025", "ALT 2025", "AutoML 2025"
]

CONFIG = {
    "keyword": "agent",
    "base_path": "Arxiv_2025_Agent_Results",
    "search_url": "https://arxiv.org/search/advanced"
}
# ===============================================

def fetch_from_arxiv_batch():
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36'}
    
    if not os.path.exists(CONFIG['base_path']):
        os.makedirs(CONFIG['base_path'])

    for conf in CONFERENCES:
        # 创建会议文件夹
        safe_name = conf.replace(" ", "_")
        conf_dir = os.path.join(CONFIG['base_path'], safe_name)
        os.makedirs(conf_dir, exist_ok=True)
        titles_log = os.path.join(conf_dir, f"{safe_name}_titles.txt")
        
        print(f"\n[*] 正在 arXiv 检索: {conf} ...")
        
        # 构建搜索参数
        params = {
            "advanced": "",
            "terms-0-term": conf,
            "terms-0-operator": "AND",
            "terms-0-field": "all",
            "terms-1-term": CONFIG['keyword'],
            "terms-1-operator": "AND",
            "terms-1-field": "title",
            "classification-computer_science": "y",
            "date-filter_by": "specific_year",
            "date-year": "2025",
            "size": 50
        }

        try:
            res = requests.get(CONFIG['search_url'], params=params, headers=headers, timeout=30)
            soup = BeautifulSoup(res.text, 'html.parser')
            results = soup.find_all('li', class_='arxiv-result')
            
            if not results:
                print(f"    [!] 未在 arXiv 发现匹配 {conf} 的论文。")
                continue

            print(f"    [√] 发现 {len(results)} 篇相关论文。")
            
            with open(titles_log, "w", encoding="utf-8") as f_log:
                for item in results:
                    # 1. 提取标题
                    title_tag = item.find('p', class_='title')
                    title = title_tag.get_text().strip() if title_tag else "Unknown"
                    
                    # 2. 提取 PDF 链接
                    pdf_link_tag = item.find('a', text=re.compile('pdf'))
                    if not pdf_link_tag: continue
                    pdf_url = pdf_link_tag['href']

                    # 3. 记录并下载
                    f_log.write(title + "\n")
                    clean_title = re.sub(r'[\\/*?:"<>|]', "", title)[:100]
                    file_path = os.path.join(conf_dir, f"{clean_title}.pdf")

                    if not os.path.exists(file_path):
                        print(f"        下载: {title[:40]}...")
                        try:
                            pdf_data = requests.get(pdf_url, headers=headers, timeout=60).content
                            with open(file_path, 'wb') as f:
                                f.write(pdf_data)
                            time.sleep(2) # 严格遵守 arXiv 的频率限制
                        except: pass
            
        except Exception as e:
            print(f"    [!] 处理 {conf} 时发生错误: {e}")

if __name__ == "__main__":
    fetch_from_arxiv_batch()