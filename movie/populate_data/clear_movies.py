"""
清空数据库中的电影数据和标签数据。

注意：本模块不在 import 时执行 django.setup()，避免与其它脚本/命令的 setup 冲突。
请确保调用方已正确设置 DJANGO_SETTINGS_MODULE 并执行 django.setup()。
"""


def clear_movie_tags():
    from movie.models import Movie, Tags
    Movie.objects.all().delete()
    Tags.objects.all().delete()


if __name__ == "__main__":
    import os
    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "movierecomend.settings")
    django.setup()
    clear_movie_tags()
