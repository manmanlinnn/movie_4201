import datetime
import os
import sys

import django
import ast

# 将top250数据写入数据库

# 允许从任意工作目录运行：把项目根目录加入 sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "movierecomend.settings")

django.setup()

import csv
import re
from movie.models import Tags, Movie
from populate_data.clear_movies import clear_movie_tags


# ss = '1994-09-10(多伦多电影节)'
def parse_time(time_str):
    time = time_str.split('-')
    years = time[0]
    if len(time) > 1:
        month = time[1]
    else:
        month = 1
    if len(time) > 2:
        day = time[2]
    else:
        day = 1
    time = datetime.date(int(years), int(month), int(day))

    return str(time)


def replace_special_char(name):
    special_char = r'[\\/:*?#@！%!"<>|：\s]'
    return re.sub(special_char, '_', name)


def _normalize_tags(tags_str):
    """不同类型之间只保留一个 /。"""
    if not tags_str or not isinstance(tags_str, str):
        return []
    s = re.sub(r'/+', '/', tags_str.strip()).strip('/')
    return [t.strip() for t in s.split('/') if t.strip()]


def populate_movies(filename, use_csv_image=False):
    """
    从 CSV 导入电影。use_csv_image=True 时使用 CSV 中的 image_link 原样（如 img/xxx.png），
    适用于 douban_details.csv（图片已保存到 media/img/）。
    """
    opener = open(filename, 'r', encoding='utf-8')
    reader = csv.reader(opener)
    next(reader)
    for line in reader:
        if len(line) < 13:
            continue
        id, title, image_link, country, years, director_description, leader, star, description, tags, imdb, language, time_length = line[0], line[1], line[2], line[3], line[4], line[5], line[6], line[7], line[8], line[9], line[10], line[11], line[12]

        origin_years = years
        years = re.search(pattern=r'\d{4}?(-\d{0,2})?(-\d{0,2})', string=years)
        if years is None:
            years = origin_years.split('(')[0].strip()
        else:
            years = years[0]
        res = re.match(r'[\d.]*', star)
        int_d_rate_num = int(float(res[0])) if res and res[0] else 0
        pic_name = (image_link.strip() if use_csv_image else ('movie_cover/' + replace_special_char(title) + '.png'))
        try:
            years_parsed = parse_time(years)
        except (ValueError, TypeError):
            years_parsed = datetime.date.today()
        try:
            leader_parsed = '/'.join(ast.literal_eval(leader)) if leader.strip().startswith('[') else leader
        except (ValueError, SyntaxError):
            leader_parsed = leader[:1024] if leader else ''
        movie, created = Movie.objects.get_or_create(name=title.strip(), defaults={'image_link': pic_name, 'country': country.strip(),
                                                                           'years': years_parsed, 'leader': leader_parsed,
                                                                           'd_rate_nums': int_d_rate_num,
                                                                           'd_rate': star.strip(), 'intro': description.strip(),
                                                                           'director': director_description.strip(),
                                                                           'imdb_link': (imdb.strip() if imdb.strip() else None)
                                                                           })
        print('movie', movie, 'created', created)
        tag_list = _normalize_tags(tags)
        for tag in tag_list:
            tag_obj, _ = Tags.objects.get_or_create(name=tag)
            movie.tags.add(tag_obj.id)
    opener.close()


if __name__ == '__main__':
    import argparse

    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    default_files = [
        os.path.join(project_root, 'csv_data', 'top250.csv'),
        os.path.join(project_root, 'csv_data', 'movies_3.csv'),
    ]
    douban_csv = os.path.join(project_root, 'csv_data', 'douban_details.csv')

    parser = argparse.ArgumentParser(description="从 csv_data 导入电影/标签数据")
    parser.add_argument(
        "--clear",
        action="store_true",
        help="导入前清空 Movie/Tags（会删除已有电影与标签，慎用）",
    )
    parser.add_argument(
        "--files",
        nargs="*",
        default=None,
        help="指定要导入的 CSV 文件路径",
    )
    parser.add_argument(
        "--douban",
        action="store_true",
        help="导入 csv_data/douban_details.csv（使用 CSV 中的图片路径，如 img/xxx.png）",
    )
    args = parser.parse_args()

    if args.clear:
        clear_movie_tags()

    if args.douban:
        if not os.path.exists(douban_csv):
            raise FileNotFoundError(f"CSV 文件不存在: {douban_csv}")
        populate_movies(douban_csv, use_csv_image=True)
    else:
        files = args.files if args.files is not None else default_files
        for f in files:
            if not os.path.exists(f):
                raise FileNotFoundError(f"CSV 文件不存在: {f}")
            populate_movies(f, use_csv_image=False)
