import os
import re
import requests
from bs4 import BeautifulSoup
import time

# ==================== 配置区 ====================
# 在列表中添加你想爬取的会议 URL
CONFERENCE_URLS = [
    "https://aclanthology.org/events/acl-2025/",
    "https://aclanthology.org/events/emnlp-2025/",
    "https://aclanthology.org/events/naacl-2025/",
    "https://aclanthology.org/events/coling-2025/",
    "https://aclanthology.org/events/ijcnlp-2025/"
]

CONFIG = {
    "keyword": "agent",
    "base_save_path": "Paper_Titles_Analysis"  # 总的根目录
}
# ===============================================

def batch_extract_titles():
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    }

    # 创建总根目录
    if not os.path.exists(CONFIG['base_save_path']):
        os.makedirs(CONFIG['base_save_path'])

    for url in CONFERENCE_URLS:
        # 1. 从 URL 中提取会议名称作为文件夹名 (例如: acl-2025)
        # 匹配 URL 中 events/ 之后的部分
        folder_name = url.strip('/').split('/')[-1]
        conference_dir = os.path.join(CONFIG['base_save_path'], folder_name)
        
        if not os.path.exists(conference_dir):
            os.makedirs(conference_dir)

        print(f"\n[*] 正在处理会议: {folder_name}")
        
        try:
            response = requests.get(url, headers=headers, timeout=20)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # ACL Anthology 标准条目定位
            paper_entries = soup.find_all('p', class_='d-sm-flex')
            
            titles_found = []
            for entry in paper_entries:
                title_tag = entry.find('strong').find('a') if entry.find('strong') else None
                if title_tag:
                    title = title_tag.get_text().strip()
                    if CONFIG['keyword'].lower() in title.lower():
                        titles_found.append(title)

            # 2. 保存到对应文件夹下的 titles.txt
            save_path = os.path.join(conference_dir, f"{folder_name}_titles.txt")
            with open(save_path, "w", encoding="utf-8") as f:
                for t in titles_found:
                    f.write(t + "\n")
            
            print(f"    [√] 成功！找到 {len(titles_found)} 篇关于 '{CONFIG['keyword']}' 的论文。")
            print(f"    [√] 已保存至: {save_path}")
            
            # 礼貌延迟，防止请求过快
            time.sleep(1)

        except Exception as e:
            print(f"    [!] 会议 {folder_name} 处理出错: {e}")

    print(f"\n{'='*40}")
    print(f"所有任务处理完毕！数据存放在: {os.path.abspath(CONFIG['base_save_path'])}")

if __name__ == "__main__":
    batch_extract_titles()