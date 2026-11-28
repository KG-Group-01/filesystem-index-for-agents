import os
import re
import requests
from bs4 import BeautifulSoup
import time

CONFIG = {
    # 搜索 2025 年、包含 AAAI 和 agent 的论文
    "search_url": "https://arxiv.org/search/advanced",
    "params": {
        "advanced": "",
        "terms-0-term": "AAAI 2025",
        "terms-0-operator": "AND",
        "terms-0-field": "all",
        "terms-1-term": "agent",
        "terms-1-operator": "AND",
        "terms-1-field": "title",
        "classification-computer_science": "y",
        "date-filter_by": "specific_year",
        "date-year": "2025",
        "size": 50
    },
    "save_folder": "AAAI_2025_arXiv_Agent",
    "base_url": "https://arxiv.org"
}

def download_from_arxiv(cfg):
    if not os.path.exists(cfg['save_folder']):
        os.makedirs(cfg['save_folder'], exist_ok=True)
    
    titles_log = os.path.join(cfg['save_folder'], "arxiv_titles.txt")
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36'}

    response = requests.get(cfg['search_url'], params=cfg['params'], headers=headers)
    soup = BeautifulSoup(response.text, 'html.parser')

    results = soup.find_all('li', class_='arxiv-result')

    download_count = 0
    with open(titles_log, "w", encoding="utf-8") as f_log:
        for res in results:
            # 1. 提取标题
            title_tag = res.find('p', class_='title')
            title = title_tag.get_text().strip() if title_tag else "Unknown"
            
            # 2. 提取 PDF 链接
            pdf_link_tag = res.find('a', text=re.compile('pdf'))
            if not pdf_link_tag: continue
            pdf_url = pdf_link_tag['href']

            # 记录并下载
            f_log.write(title + "\n")
            clean_title = re.sub(r'[\\/*?:"<>|]', "", title)[:100]
            file_path = os.path.join(cfg['save_folder'], f"{clean_title}.pdf")

            if not os.path.exists(file_path):
                pdf_data = requests.get(pdf_url, headers=headers, timeout=60).content
                with open(file_path, 'wb') as f:
                    f.write(pdf_data)
                download_count += 1
                time.sleep(2) 


if __name__ == "__main__":
    download_from_arxiv(CONFIG)