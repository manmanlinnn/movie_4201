"""
历史脚本：从 movies.csv 导入数据（该项目主入口建议使用 populate_data/populate_movies.py）。

修正：DJANGO_SETTINGS_MODULE 指向 movierecomend.settings，避免脚本无法运行。
"""

import os
import re
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "movierecomend.settings")
django.setup()

from movie.models import Movie, Tags


def import_from_movies_csv(csv_path="movies.csv", clear_first=False):
    if clear_first:
        Movie.objects.all().delete()
        Tags.objects.all().delete()

    opener = open(csv_path, 'r', encoding='utf-8')
    lines = opener.readlines()
    for line in lines[1:]:
        id, name, image_link, country, years, director_description, leader, star, description, tags, flag = tuple(line.strip().split(','))
        res = re.match(r'\d*', star)
        int_d_rate_num = int(res[0]) if res else 0
        movie = Movie.objects.create(
            name=name,
            country=country,
            years=years,
            leader=leader,
            d_rate_nums=int_d_rate_num,
            d_rate=star,
            intro=description,
            director=director_description,
        )
        tags = [tag.strip() for tag in tags.split('/')]
        for tag in tags:
            tag_obj, _ = Tags.objects.get_or_create(name=tag)
            movie.tags.add(tag_obj.id)


if __name__ == "__main__":
    import_from_movies_csv(csv_path="movies.csv", clear_first=True)
