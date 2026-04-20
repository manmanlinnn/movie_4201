# -*- coding: utf-8 -*-
"""
从豆瓣列表页爬取当前页所有电影 ID。

支持的链接格式：
1) 选电影页（JS 渲染）：a[href*="uri=/movie/37825206"] -> 37825206
2) 排行榜/详情链接：a[href*="/subject/36907263/"] -> 36907263

说明：explore 选电影页是前端 JS 渲染，直接 requests 拿不到列表；
建议用「排行榜」等服务端渲染页，或把保存下来的 HTML 文件路径传给脚本。
"""
import re
import sys
import os

try:
    import requests
except ImportError:
    print('请先安装: pip install requests')
    sys.exit(1)

from bs4 import BeautifulSoup


HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
}


def get_movie_ids_from_url(page_url):
    """请求一个豆瓣列表页，解析出该页所有电影 ID。"""
    resp = requests.get(page_url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or 'utf-8'
    return parse_movie_ids_from_html(resp.text)


def parse_movie_ids_from_html(html):
    """
    从 HTML 中解析所有电影 ID。
    支持两种链接：uri=/movie/数字、/subject/数字/
    """
    soup = BeautifulSoup(html, 'lxml')
    ids = []
    seen = set()

    # 1) ul.subject-list-list > li > a[href*="uri=/movie/"]
    ul = soup.find('ul', class_='subject-list-list')
    if ul:
        for li in ul.find_all('li', recursive=False):
            a = li.find('a', href=re.compile(r'uri=/movie/\d+'))
            if a and a.get('href'):
                mid = _extract_id_from_uri_movie(a['href'])
                if mid is not None and mid not in seen:
                    seen.add(mid)
                    ids.append(mid)

    # 2) 全局：uri=/movie/数字
    if not ids:
        for a in soup.find_all('a', href=re.compile(r'uri=/movie/(\d+)')):
            href = a.get('href') or ''
            mid = _extract_id_from_uri_movie(href)
            if mid is not None and mid not in seen:
                seen.add(mid)
                ids.append(mid)

    # 3) 全局：/subject/数字/ （排行榜、详情页等）
    for a in soup.find_all('a', href=re.compile(r'/subject/(\d+)/?')):
        href = a.get('href') or ''
        mid = _extract_id_from_subject(href)
        if mid is not None and mid not in seen:
            seen.add(mid)
            ids.append(mid)

    return ids


def _extract_id_from_uri_movie(href):
    """dispatch?uri=/movie/37825206 -> 37825206"""
    if not href:
        return None
    m = re.search(r'/movie/(\d+)', href)
    return int(m.group(1)) if m else None


def _extract_id_from_subject(href):
    """/subject/36907263/ 或 movie.douban.com/subject/36907263 -> 36907263"""
    if not href:
        return None
    m = re.search(r'/subject/(\d+)/?', href)
    return int(m.group(1)) if m else None


def main():
    # 默认用「排行榜」页（服务端渲染，直接能拿到电影 ID）
    url_or_file = 'https://movie.douban.com/chart'
    if len(sys.argv) > 1:
        url_or_file = sys.argv[1].strip()

    if url_or_file.startswith('http://') or url_or_file.startswith('https://'):
        print('正在请求:', url_or_file)
        try:
            ids = get_movie_ids_from_url(url_or_file)
        except Exception as e:
            print('请求或解析失败:', e)
            sys.exit(1)
    else:
        # 本地 HTML 文件（例如浏览器里「选电影」页另存为后传进来）
        path = os.path.abspath(url_or_file)
        if not os.path.isfile(path):
            print('文件不存在:', path)
            sys.exit(1)
        print('正在解析本地文件:', path)
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            html = f.read()
        ids = parse_movie_ids_from_html(html)

    print('本页共解析到 {} 个电影 ID:'.format(len(ids)))
    for i, mid in enumerate(ids, 1):
        print('  {}: {}'.format(i, mid))

    out_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'douban_movie_ids.txt')
    with open(out_file, 'w', encoding='utf-8') as f:
        f.write('\n'.join(map(str, ids)))
    print('已保存到:', out_file)


if __name__ == '__main__':
    main()
