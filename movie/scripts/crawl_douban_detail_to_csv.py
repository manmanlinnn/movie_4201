# -*- coding: utf-8 -*-
"""
根据豆瓣电影 ID 爬取详情页，按 top250.csv 的字段保存为新 CSV。

详情页 URL：https://movie.douban.com/subject/{id}/
豆瓣详情页多为 JS 渲染，需用 Selenium 获取完整 HTML，否则 requests 常得到空页或 403。

用法：
  python crawl_douban_detail_to_csv.py [--input douban_movie_ids.txt] [--output csv_data/douban_details.csv]
  python crawl_douban_detail_to_csv.py --limit 10
"""
import re
import sys
import os
import csv
import time
import argparse

try:
    import requests
except ImportError:
    requests = None

from bs4 import BeautifulSoup

# 与 top250.csv 表头一致（含空格）
CSV_HEADER = ['id', 'title ', 'image_link ', 'country ', 'years ', 'director_description', 'leader', 'star ', 'description', 'all_tags', 'imdb', 'language', 'time_length']

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    'Referer': 'https://movie.douban.com/',
}


def _create_driver():
    """创建 Chrome 驱动，用于 Selenium 抓取。"""
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
    except ImportError:
        print('使用 Selenium 需安装: pip install selenium')
        sys.exit(1)
    opts = Options()
    opts.add_argument('--no-sandbox')
    opts.add_argument('--disable-dev-shm-usage')
    opts.add_argument('--disable-gpu')
    opts.add_argument('--window-size=1920,1080')
    opts.add_argument(
        'user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    )
    try:
        driver = webdriver.Chrome(options=opts)
    except Exception:
        try:
            from webdriver_manager.chrome import ChromeDriverManager
            from selenium.webdriver.chrome.service import Service
            service = Service(ChromeDriverManager().install())
            driver = webdriver.Chrome(service=service, options=opts)
        except ImportError:
            print('Chrome 驱动未找到，可安装: pip install webdriver-manager')
            raise
    return driver


def fetch_subject_page_selenium(driver, movie_id, wait_sec=3):
    """用 Selenium 打开详情页并返回完整 HTML；等待海报出现再返回（便于截图/解析）。"""
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    url = 'https://movie.douban.com/subject/{}/'.format(movie_id)
    driver.get(url)
    time.sleep(wait_sec)
    # 等待海报区域出现，方便后续截图或解析到真实 src
    try:
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, '#mainpic img'))
        )
        time.sleep(0.5)
    except Exception:
        pass
    return driver.page_source


def fetch_subject_page(movie_id):
    """requests 请求（豆瓣常 403 或返回载入中，仅作备用）。"""
    if not requests:
        return ''
    url = 'https://movie.douban.com/subject/{}/'.format(movie_id)
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        resp.encoding = resp.apparent_encoding or 'utf-8'
        return resp.text
    except Exception:
        return ''


def parse_info_block(info_text):
    """
    解析 #info 区域文本，提取 导演/主演/类型/制片国家/语言/上映日期/片长/IMDb 等。
    格式多为 "标签: 值" 或 "标签:\n值"。
    """
    result = {}
    # 按换行或 <br> 分片后，每段可能是 "导演: 张三" 或 "主演: 李四 / 王五"
    for part in re.split(r'[\n\r]+', info_text):
        part = part.strip()
        if not part:
            continue
        m = re.match(r'^([^:：]+)[:：]\s*(.*)$', part)
        if m:
            key, val = m.group(1).strip(), m.group(2).strip()
            key = key.replace(' ', '')
            if key in result and result[key]:
                result[key] = result[key] + ' ' + val
            else:
                result[key] = val
    return result


def parse_subject_page(html, movie_id):
    """
    解析详情页 HTML，返回与 top250 一致的字段字典。
    字段：id, title, image_link, country, years, director_description, leader, star, description, all_tags, imdb, language, time_length
    """
    soup = BeautifulSoup(html, 'lxml')
    row = {
        'id': '',
        'title ': '',
        'image_link ': '',
        'country ': '',
        'years ': '',
        'director_description': '',
        'leader': '',
        'star ': '',
        'description': '',
        'all_tags': '',
        'imdb': '',
        'language': '',
        'time_length': '',
    }

    # 标题：#content h1，去掉年份 span
    h1 = soup.select_one('#content h1')
    if h1:
        year_span = h1.find('span', class_='year')
        if year_span:
            year_span.decompose()
        row['title '] = h1.get_text(strip=True) or ''

    # 海报：豆瓣结构为 #mainpic > a.nbgnbg > img，懒加载时可能在 data-src
    img = (
        soup.select_one('#mainpic a.nbgnbg img') or
        soup.select_one('#mainpic img') or
        soup.select_one('.subject img') or
        soup.select_one('img[rel="v:image"]')
    )
    if img:
        row['image_link '] = (
            (img.get('src') or img.get('data-src') or '').strip()
        )
    # 若无 src，尝试任意 #mainpic 内带 doubanio 的 img
    if not (row['image_link '] or '').strip() and soup.select_one('#mainpic'):
        for tag in soup.select_one('#mainpic').find_all('img'):
            u = (tag.get('src') or tag.get('data-src') or '').strip()
            if u and 'doubanio.com' in u:
                row['image_link '] = u
                break

    # 评分
    rating = soup.select_one('.rating_num') or soup.select_one('strong[property="v:average"]')
    if rating:
        row['star '] = rating.get_text(strip=True) or ''

    # 简介：豆瓣在 div#link-report-intra 内的 span[property="v:summary"] 中放完整简介
    summary = (
        soup.select_one('#link-report-intra span[property="v:summary"]') or
        soup.select_one('#link-report span[property="v:summary"]') or
        soup.select_one('#link-report-intra .short') or
        soup.select_one('#link-report-intra .all') or
        soup.select_one('#link-report .short span') or
        soup.select_one('#link-report .short') or
        soup.select_one('#link-report .all span') or
        soup.select_one('#link-report .all') or
        soup.select_one('.related-info + div') or
        soup.select_one('#link-report div')
    )
    if summary:
        row['description'] = summary.get_text(separator='\n', strip=True) or ''
    if not (row['description'] or '').strip():
        for container in (soup.select_one('#link-report-intra'), soup.select_one('#link-report')):
            if container:
                row['description'] = container.get_text(separator='\n', strip=True) or ''
                if (row['description'] or '').strip():
                    break

    # 信息区 #info：豆瓣用 <br/> 分隔，每段为 "导演:" + <span class="attrs">或 "主演: 张三 / 李四"
    info = soup.select_one('#info')
    if info:
        parsed = {}
        # 方法1：按 <br/> 分段，每段内是 "标签: 值" 或 "标签:" + span.attrs 的文本
        raw_html = str(info)
        segments = re.split(r'<br\s*/?\s*>', raw_html, flags=re.I)
        for seg in segments:
            seg_soup = BeautifulSoup(seg, 'lxml')
            text = seg_soup.get_text(separator=' ', strip=True)
            m = re.match(r'^([^:：]+)[:：]\s*(.*)$', text)
            if m:
                k = m.group(1).strip().replace(' ', '')
                v = m.group(2).strip()
                if k and v and (k not in parsed or not parsed[k]):
                    parsed[k] = v
        # 方法2：整段按换行拆 "标签: 值"
        full_text = info.get_text(separator='\n', strip=True)
        for line in full_text.split('\n'):
            line = line.strip()
            m = re.match(r'^([^:：]+)[:：]\s*(.*)$', line)
            if m:
                k, v = m.group(1).strip().replace(' ', ''), m.group(2).strip()
                if k and v and (k not in parsed or not parsed[k]):
                    parsed[k] = v
        # 方法3：span.pl + span.attrs（值在紧邻兄弟）
        for pl in info.select('span.pl'):
            key = pl.get_text(strip=True).rstrip('：:').strip().replace(' ', '')
            if not key:
                continue
            val = ''
            for sib in pl.next_siblings:
                if getattr(sib, 'name', None) == 'span' and sib.get('class') and 'attrs' in sib.get('class', []):
                    val = sib.get_text(strip=True)
                    break
                if hasattr(sib, 'get_text'):
                    t = sib.get_text(strip=True)
                    if t and not re.match(r'^[^:：]+[:：]\s*$', t):
                        val = t
                        break
            if val and (key not in parsed or not parsed[key]):
                parsed[key] = val
        if not parsed:
            parsed = parse_info_block(full_text)

        row['director_description'] = (parsed.get('导演') or '').strip()
        row['country '] = (parsed.get('制片国家/地区') or parsed.get('制片国家') or '').strip()
        row['years '] = (parsed.get('上映日期') or parsed.get('首播') or '').strip()
        row['language'] = (parsed.get('语言') or '').strip()
        row['time_length'] = (parsed.get('片长') or '').strip()
        row['all_tags'] = (parsed.get('类型') or '').strip().replace(' ', '/')
        leader_text = (parsed.get('主演') or '').strip()
        if not leader_text and info:
            actor_links = info.select('a[href*="/celebrity/"]')
            if actor_links:
                names = [a.get_text(strip=True) for a in actor_links if a.get_text(strip=True)]
                if names:
                    leader_text = ' / '.join(names)
        if leader_text:
            leader_text = leader_text.replace('更多...', '').replace('更多', '').strip()
            parts = [p.strip() for p in re.split(r'\s*/\s*', leader_text) if p.strip()]
            row['leader'] = str(parts) if parts else leader_text
        else:
            row['leader'] = leader_text or ''
        # 导演若仍空，尝试 #info 里第一个影人链接（多为导演）
        if not (row['director_description'] or '').strip() and info:
            first_celebrity = info.select_one('a[href*="/celebrity/"]')
            if first_celebrity:
                row['director_description'] = first_celebrity.get_text(strip=True) or ''

        imdb_a = info.select_one('a[href*="imdb.com"]')
        if imdb_a and imdb_a.get('href'):
            row['imdb'] = imdb_a['href'].strip()
        else:
            row['imdb'] = (parsed.get('IMDb') or '').strip()

    return row


def _image_headers(movie_id):
    """下载豆瓣图床图片时需带 Referer，与旧爬虫一致用完整请求头。"""
    h = dict(HEADERS)
    h['Referer'] = 'https://movie.douban.com/subject/{}/'.format(movie_id)
    return h


def download_cover(img_url, movie_id, media_root):
    """
    下载封面图到 media/img/{movie_id}.jpg（或 .webp/.png），返回相对路径如 img/37825206.jpg。
    借鉴 movie_it/douban_crawler.py：请求头带 Referer、按 1024 字节分块写入。
    失败时尝试 aiohttp，再失败返回 None。
    """
    if not img_url or not img_url.startswith('http'):
        return None
    ext = '.jpg'
    if '.png' in img_url.lower():
        ext = '.png'
    elif '.webp' in img_url.lower():
        ext = '.webp'
    save_dir = os.path.join(media_root, 'img')
    os.makedirs(save_dir, exist_ok=True)
    save_path = os.path.join(save_dir, '{}{}'.format(movie_id, ext))
    rel_path = 'img/{}{}'.format(movie_id, ext)
    headers = _image_headers(movie_id)

    # 方式1：requests + 1024 字节分块（与旧爬虫 write_images 一致，用 iter_content 避免 gzip 未解压）
    try:
        if requests:
            r = requests.get(img_url, headers=headers, timeout=20, stream=True)
            r.raise_for_status()
            with open(save_path, 'wb') as f:
                for chunk in r.iter_content(1024):
                    if chunk:
                        f.write(chunk)
            if os.path.getsize(save_path) > 0:
                return rel_path
    except Exception:
        pass

    # 方式2：aiohttp（与 movie_it/douban_crawler.py 一致）
    try:
        import asyncio
        import aiohttp
        async def _fetch():
            async with aiohttp.ClientSession() as session:
                async with session.get(img_url, headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                    resp.raise_for_status()
                    with open(save_path, 'wb') as f:
                        while True:
                            chunk = await resp.content.read(1024)
                            if not chunk:
                                break
                            f.write(chunk)
        asyncio.run(_fetch())
        if os.path.isfile(save_path) and os.path.getsize(save_path) > 0:
            return rel_path
    except Exception:
        pass
    if os.path.isfile(save_path):
        try:
            os.remove(save_path)
        except Exception:
            pass
    return None


def save_poster_via_selenium_screenshot(driver, movie_id, media_root):
    """
    不依赖图片 URL：用 Selenium 对海报元素截图保存到 media/img/{id}.png。
    豆瓣图床限流时用这招最稳，直接截页面上的图。
    返回相对路径 img/{id}.png，失败返回 None。
    """
    if not driver:
        return None
    save_dir = os.path.join(media_root, 'img')
    os.makedirs(save_dir, exist_ok=True)
    save_path = os.path.join(save_dir, '{}.png'.format(movie_id))
    rel_path = 'img/{}.png'.format(movie_id)
    try:
        from selenium.webdriver.common.by import By
        # 先试海报 img，再试整个 #mainpic
        el = None
        for selector in ('#mainpic img', '#mainpic a.nbgnbg img', '#mainpic'):
            try:
                el = driver.find_element(By.CSS_SELECTOR, selector)
                if el and el.is_displayed():
                    break
            except Exception:
                continue
        if not el or not el.is_displayed():
            return None
        try:
            # Selenium 4: element.screenshot(filename)
            if el.screenshot(save_path) and os.path.isfile(save_path) and os.path.getsize(save_path) > 0:
                return rel_path
        except (AttributeError, Exception):
            try:
                with open(save_path, 'wb') as f:
                    f.write(el.screenshot_as_png)
                if os.path.getsize(save_path) > 0:
                    return rel_path
            except Exception:
                pass
    except Exception:
        pass
    if os.path.isfile(save_path):
        try:
            os.remove(save_path)
        except Exception:
            pass
    return None


def read_movie_ids(path, limit=None):
    """从文件读取电影 ID，每行一个。"""
    with open(path, 'r', encoding='utf-8') as f:
        ids = [line.strip() for line in f if line.strip()]
    if limit:
        ids = ids[:limit]
    return ids


def main():
    parser = argparse.ArgumentParser(description='根据豆瓣电影 ID 爬详情页并保存为 CSV')
    parser.add_argument('--input', '-i', default=None, help='ID 列表文件，默认 douban_movie_ids.txt')
    parser.add_argument('--output', '-o', default=None, help='输出 CSV 路径，默认 csv_data/douban_details.csv')
    parser.add_argument('--limit', '-n', type=int, default=None, help='只爬前 N 条，用于测试')
    parser.add_argument('--delay', type=float, default=2.0, help='每请求一次后的间隔秒数')
    parser.add_argument('--no-selenium', action='store_true', help='仅用 requests（豆瓣常返回空，不推荐）')
    parser.add_argument('--no-download-image', action='store_true', help='不下载封面图，CSV 保留原 URL')
    args = parser.parse_args()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(script_dir)

    input_file = args.input or os.path.join(project_root, 'douban_movie_ids.txt')
    output_file = args.output or os.path.join(project_root, 'csv_data', 'douban_details.csv')
    media_root = os.path.join(project_root, 'media')

    if not os.path.isfile(input_file):
        print('ID 文件不存在:', input_file)
        print('请先运行 crawl_douban_chart_loadmore.py 生成 douban_movie_ids.txt')
        sys.exit(1)

    ids = read_movie_ids(input_file, args.limit)
    print('共 {} 个电影 ID，输出: {}'.format(len(ids), output_file))
    use_selenium = not args.no_selenium
    if use_selenium:
        print('使用 Selenium 获取详情页（避免 403/空页）…')
        driver = _create_driver()
    else:
        driver = None

    os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)

    try:
        with open(output_file, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=CSV_HEADER, quoting=csv.QUOTE_MINIMAL)
            writer.writeheader()
            f.flush()

            for idx, mid in enumerate(ids):
                if not mid or not mid.isdigit():
                    continue
                try:
                    if use_selenium and driver:
                        html = fetch_subject_page_selenium(driver, mid, wait_sec=2)
                    else:
                        html = fetch_subject_page(mid)
                    if not html or ('载入中' in html and '#info' not in html):
                        print('  [{}] {} 页面为空或未渲染，跳过'.format(idx + 1, mid))
                        continue
                    row = parse_subject_page(html, mid)
                    row['id'] = idx
                    # 若解析未得到海报地址且在用 Selenium，从页面 DOM 再取一次（懒加载等）
                    img_url = (row.get('image_link ') or '').strip()
                    if not img_url and use_selenium and driver:
                        try:
                            from selenium.webdriver.common.by import By
                            el = driver.find_element(By.CSS_SELECTOR, '#mainpic img')
                            img_url = (el.get_attribute('src') or el.get_attribute('data-src') or '').strip()
                            if img_url:
                                row['image_link '] = img_url
                        except Exception:
                            pass
                    # 封面：先试 URL 下载，失败再用 Selenium 对海报元素截图（不依赖图床）
                    if not args.no_download_image:
                        local_path = None
                        if img_url:
                            local_path = download_cover(img_url, mid, media_root)
                        if not local_path and use_selenium and driver:
                            local_path = save_poster_via_selenium_screenshot(driver, mid, media_root)
                            if local_path:
                                print('  [{}] {} 海报已用截图保存'.format(idx + 1, mid))
                        if local_path:
                            row['image_link '] = local_path
                    writer.writerow(row)
                    f.flush()
                    title_preview = (row.get('title ') or '').strip()[:50]
                    print('  [{}] {} - {}'.format(idx + 1, mid, title_preview or '(无标题)'))
                except Exception as e:
                    print('  [{}] {} 失败: {}'.format(idx + 1, mid, e))
                time.sleep(args.delay)

        print('已保存到:', output_file)
    finally:
        if driver:
            driver.quit()


if __name__ == '__main__':
    main()
