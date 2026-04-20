import json
import random
from collections import Counter
from functools import wraps

from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Q, Count, Avg
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from rest_framework.renderers import JSONRenderer

from movie_it.cache_keys import USER_CACHE, ITEM_CACHE
from movie_it.recommend_movies import recommend_by_user_id, recommend_by_item_id, recommend_related_movies
from .forms import *
from .models import Comment, CommentReply, LikeComment


def movies_paginator(movies, page):
    paginator = Paginator(movies, 12)
    if page is None:
        page = 1
    movies = paginator.page(page)
    return movies


def _build_item_recommend_list(user_id=None, current_movie=None, limit=15):
    if user_id is None:
        return []

    exclude_ids = []
    if current_movie is not None:
        exclude_ids.append(current_movie.id)

    # “你可能喜欢”必须跟当前登录用户实时对应，避免切换用户或刚选标签后仍看到旧结果。
    movie_list = recommend_by_item_id(user_id, k=max(limit, 30))

    if exclude_ids:
        movie_list = [movie for movie in movie_list if movie.id not in exclude_ids]
    return movie_list[:limit]


# from django.urls import HT
# json response
class JSONResponse(HttpResponse):
    def __init__(self, data, **kwargs):
        content = JSONRenderer().render(data)
        kwargs["content_type"] = "application/json;"
        super(JSONResponse, self).__init__(content, **kwargs)


# 登录功能
def login(request):
    if request.method == "POST":
        form = Login(request.POST)
        if form.is_valid():
            username = form.cleaned_data["username"]
            password = form.cleaned_data["password"]
            result = User.objects.filter(username=username)
            if result:
                user = User.objects.get(username=username)
                if user.password == password:
                    new = request.session.get('new')
                    new_username = request.session.get('new_username')
                    is_new_user = bool(new and (not new_username or new_username == username))
                    request.session.flush()
                    request.session["login_in"] = True
                    request.session["user_id"] = user.id
                    request.session["name"] = username
                    if is_new_user:
                        request.session['new'] = new
                        request.session['new_username'] = username
                    cache.delete(USER_CACHE.format(user_id=user.id))
                    cache.delete(ITEM_CACHE.format(user_id=user.id))
                    # 用户第一次注册，需要选标签
                    if is_new_user:
                        tags = Tags.objects.all()
                        print('goto choose tag')
                        return render(request, 'choose_tag.html', {'tags': tags})
                    return redirect(reverse("index"))
                else:
                    msg = "密码错误"
                    return render(
                        request, "login.html", {"form": form, "message": msg, "errormsg": msg}
                    )
            else:
                msg = "账号不存在"
                return render(
                    request, "login.html", {"form": form, "message": msg, "errormsg": msg}
                )
    else:
        form = Login()
        return render(request, "login.html", {"form": form})


# 注册功能
def register(request):
    if request.method == "POST":
        form = RegisterForm(request.POST)
        error = None
        if form.is_valid():
            username = form.cleaned_data["username"]
            password = form.cleaned_data["password2"]
            # 注册已去掉邮箱，使用空字符串兼容旧表结构
            from django.db import connection
            cursor = connection.cursor()
            try:
                cursor.execute("PRAGMA table_info(movie_user)")
                columns = [row[1] for row in cursor.fetchall()]
                has_avatar = 'avatar' in columns
                has_email = 'email' in columns
            except Exception:
                has_avatar = False
                has_email = True
            if has_avatar and has_email:
                User.objects.create(
                    username=username,
                    password=password,
                    email='',
                    avatar=None,
                )
            elif has_avatar:
                User.objects.create(
                    username=username,
                    password=password,
                    avatar=None,
                )
            elif has_email:
                User.objects.create(
                    username=username,
                    password=password,
                    email='',
                )
            else:
                User.objects.create(
                    username=username,
                    password=password,
                )
            request.session['new'] = 'true'
            request.session['new_username'] = username
            # 根据表单数据创建一个新的用户
            return redirect(reverse("login"))  # 跳转到登录界面
        else:
            return render(
                request, "register.html", {"form": form, "error": error}
            )  # 表单验证失败返回一个空表单到注册页面
    form = RegisterForm()
    return render(request, "register.html", {"form": form})


def logout(request):
    if not request.session.get("login_in", None):  # 不在登录状态跳转回首页
        return redirect(reverse("index"))
    request.session.flush()  # 清除session信息
    print('注销')
    return redirect(reverse("index"))


# def login_in(func):  # 验证用户是否登录
#     @wraps(func)
#     def wrapper(*args, **kwargs):
#         request = args[0]
#         is_login = request.session.get("login_in")
#         if is_login:
#             return func(*args, **kwargs)
#         else:
#             return redirect(reverse("login"))
#
#     return wrapper

def login_in(func):  # 验证用户是否登录
    @wraps(func)
    def wrapper(*args, **kwargs):
        request = args[0]
        is_login = request.session.get("login_in")
        user_id = request.session.get("user_id")

        # session里没有登录信息，直接去登录页
        if not is_login or not user_id:
            return redirect(reverse("login"))

        # session里有登录信息，但数据库中用户已被管理员删除
        if not User.objects.filter(id=user_id).exists():
            request.session.flush()   # 清除失效登录状态
            return redirect(reverse("login"))

        return func(*args, **kwargs)

    return wrapper


# Create your views here.
def index(request):
    order =  request.POST.get("order") or request.session.get('order')
    request.session['order']=order
    if order == 'collect':
        movies = Movie.objects.annotate(collectors=Count('collect')).order_by('-collectors')
        print(movies.query)
        title = '收藏排序'
    elif order == 'rate':
        movies = Movie.objects.all().annotate(marks=Avg('rate__mark')).order_by('-marks')
        title = '评分排序'
    elif order == 'years':
        movies = Movie.objects.order_by('-years')
        title = '时间排序'
    else:
        movies = Movie.objects.order_by('-num')
        title = '热度排序'
    paginator = Paginator(movies, 8)
    new_list = Movie.objects.order_by('-years')[:8]
    current_page = request.GET.get("page", 1)
    movies = paginator.page(current_page)
    context = {'movies': movies, 'new_list': new_list, 'title': title}

    # 首页轮播：优先使用 settings.CAROUSEL 固定 5 部（你选的电影+图片），否则按热度取 5 部
    from django.conf import settings
    carousel_config = getattr(settings, 'CAROUSEL', None)
    carousel_movies = []
    if carousel_config and len(carousel_config) >= 5:
        for item in carousel_config[:5]:
            mid = item.get('movie_id')
            if mid is None:
                continue
            try:
                m = Movie.objects.get(pk=mid)
            except Movie.DoesNotExist:
                continue
            img = (item.get('image') or '').strip()
            if not img:
                img = str(m.image_link) if m.image_link else ''
            carousel_movies.append({'movie': m, 'image': img})
    if not carousel_movies:
        try:
            current_page_int = int(current_page)
        except Exception:
            current_page_int = 1
        if current_page_int == 1:
            displayed_ids = [m.id for m in movies]
            hot_page1_ids = list(Movie.objects.order_by('-num').values_list('id', flat=True)[:8])
            exclude_ids = list(set(displayed_ids) | set(hot_page1_ids))
            fallback = list(Movie.objects.order_by('-num').exclude(id__in=exclude_ids)[:5])
            if fallback:
                carousel_movies = [{'movie': m, 'image': str(m.image_link) if m.image_link else ''} for m in fallback]
    if carousel_movies:
        context['carousel_movies'] = carousel_movies
    # 首页右侧统一显示“你可能喜欢”，走基于物品的个性化推荐；未登录不展示。
    user_id = request.session.get("user_id")
    if user_id is not None:
        sidebar_recommend_list = _build_item_recommend_list(user_id=user_id, limit=3)
        if sidebar_recommend_list:
            context["sidebar_recommend_title"] = "你可能喜欢"
            context["sidebar_recommend_api_url"] = "/item_recommend/"
            context["sidebar_recommend_list"] = sidebar_recommend_list
    return render(request, 'items.html', context)

#电影详情
def movie(request, movie_id):
    movie = Movie.objects.get(pk=movie_id)
    movie.num += 1
    movie.save()
    comments = movie.comment_set.order_by("-create_time")
    user_id = request.session.get("user_id")
    movie_rate = Rate.objects.filter(movie=movie).all().aggregate(Avg('mark'))
    if movie_rate:
        movie_rate = movie_rate['mark__avg']
    else:
        movie_rate = 0
    new_list = Movie.objects.order_by('-years')[:8]
    user_recommend_list = None
    if user_id is not None:
        user_rate = Rate.objects.filter(movie=movie, user_id=user_id).first()
        user = User.objects.get(pk=user_id)
        is_collect = movie.collect.filter(id=user_id).first()
        cache_key = USER_CACHE.format(user_id=user_id)
        user_recommend_list = cache.get(cache_key)
        if user_recommend_list is None:
            user_recommend_list = recommend_by_user_id(user_id)
            cache.set(cache_key, user_recommend_list, 60 * 5)
        if user_recommend_list:
            user_recommend_list = user_recommend_list[:3]

    # 此部电影相关推荐：首屏直接渲染，与 item_recommend 接口逻辑一致，仅点「换一批」时再换
    item_recommend_title = "基于物品的个性化推荐" if user_id is not None else "此部电影相关推荐"
    item_recommend_list = _build_item_recommend_list(
        user_id=user_id,
        current_movie=movie,
        limit=3,
    )

    return render(request, "movie.html", locals())


def search_suggest(request):
    """搜索框输入时返回模糊匹配的电影名建议，用于下拉提示"""
    q = (request.GET.get("q") or "").strip()
    if not q:
        return HttpResponse(json.dumps([]), content_type="application/json")
    # 模糊匹配：电影名、导演、主演、标签
    movies = (
        Movie.objects.filter(
            Q(name__icontains=q)
            | Q(director__icontains=q)
            | Q(leader__icontains=q)
            | Q(tags__name__icontains=q)
        )
        .distinct()
        .values_list("name", "id")[:12]
    )
    suggestions = [{"name": name, "id": mid} for name, mid in movies]
    return HttpResponse(json.dumps(suggestions, ensure_ascii=False), content_type="application/json; charset=utf-8")


def search(request):  # 模糊搜索
    if request.method == "POST":  # 如果搜索界面
        key = request.POST.get("search", "").strip()
        request.session["search"] = key  # 记录搜索关键词解决跳页问题
    else:
        key = request.session.get("search", "")  # 得到关键词
    
    if not key:
        # 如果搜索关键词为空，返回空结果
        movies = Movie.objects.none()
    else:
        # 进行内容的模糊搜索：支持电影名、简介、导演、主演、标签
        movies = Movie.objects.filter(
            Q(name__icontains=key) | 
            Q(intro__icontains=key) | 
            Q(director__icontains=key) |
            Q(leader__icontains=key) |
            Q(tags__name__icontains=key)
        ).distinct()  # 使用distinct()避免重复（因为标签是多对多关系）
    
    page_num = request.GET.get("page", 1)
    movies = movies_paginator(movies, page_num)
    new_list = Movie.objects.order_by('-years')[:8]
    ctx = {"movies": movies, 'title': f'搜索结果: {key}', 'new_list': new_list}
    user_id = request.session.get("user_id")
    if user_id:
        from movie_it.recommend_movies import recommend_by_user_id
        from movie_it.cache_keys import USER_CACHE
        cache_key = USER_CACHE.format(user_id=user_id)
        user_recommend_list = cache.get(cache_key)
        if user_recommend_list is None:
            user_recommend_list = recommend_by_user_id(user_id)
            cache.set(cache_key, user_recommend_list, 60 * 5)
        if user_recommend_list:
            ctx['user_recommend_list'] = user_recommend_list[:3]
    return render(request, "items.html", ctx)

#所有标签
def all_tags(request):
    tags = Tags.objects.all()
    new_list = Movie.objects.order_by('-years')[:8]
    ctx = {'all_tags': tags, 'new_list': new_list}
    user_id = request.session.get("user_id")
    if user_id:
        cache_key = USER_CACHE.format(user_id=user_id)
        user_recommend_list = cache.get(cache_key)
        if user_recommend_list is None:
            user_recommend_list = recommend_by_user_id(user_id)
            cache.set(cache_key, user_recommend_list, 60 * 5)
        if user_recommend_list:
            ctx['user_recommend_list'] = user_recommend_list[:3]
    return render(request, "all_tags.html", ctx)

#一个标签
def one_tag(request, one_tag_id):
    tag = Tags.objects.get(id=one_tag_id)
    movies = tag.movie_set.all()
    page_num = request.GET.get("page", 1)
    movies = movies_paginator(movies, page_num)
    new_list = Movie.objects.order_by('-years')[:8]
    ctx = {"movies": movies, 'title': tag.name, 'new_list': new_list}
    user_id = request.session.get("user_id")
    if user_id:
        cache_key = USER_CACHE.format(user_id=user_id)
        user_recommend_list = cache.get(cache_key)
        if user_recommend_list is None:
            user_recommend_list = recommend_by_user_id(user_id)
            cache.set(cache_key, user_recommend_list, 60 * 5)
        if user_recommend_list:
            ctx['user_recommend_list'] = user_recommend_list[:3]
    return render(request, "items.html", ctx)

#收藏最多
def hot_movie(request):
    page_number = request.GET.get("page", 1)
    movies = Movie.objects.annotate(user_collector=Count('collect')).order_by('-user_collector')[:10]
    movies = movies_paginator(movies[:10], page_number)
    new_list = Movie.objects.order_by('-years')[:8]
    ctx = {"movies": movies, "title": "收藏最多", 'new_list': new_list}
    user_id = request.session.get("user_id")
    if user_id:
        cache_key = USER_CACHE.format(user_id=user_id)
        user_recommend_list = cache.get(cache_key)
        if user_recommend_list is None:
            user_recommend_list = recommend_by_user_id(user_id)
            cache.set(cache_key, user_recommend_list, 60 * 5)
        if user_recommend_list:
            ctx['user_recommend_list'] = user_recommend_list[:3]
    return render(request, "items.html", ctx)


# 评分最多
def most_mark(request):
    page_number = request.GET.get("page", 1)
    movies = Movie.objects.all().annotate(num_mark=Count('rate')).order_by('-num_mark')
    movies = movies_paginator(movies, page_number)
    new_list = Movie.objects.order_by('-years')[:8]
    ctx = {"movies": movies, "title": "评分最多", 'new_list': new_list}
    user_id = request.session.get("user_id")
    if user_id:
        cache_key = USER_CACHE.format(user_id=user_id)
        user_recommend_list = cache.get(cache_key)
        if user_recommend_list is None:
            user_recommend_list = recommend_by_user_id(user_id)
            cache.set(cache_key, user_recommend_list, 60 * 5)
        if user_recommend_list:
            ctx['user_recommend_list'] = user_recommend_list[:3]
    return render(request, "items.html", ctx)


# 浏览最多
def most_view(request):
    page_number = request.GET.get("page", 1)
    movies = Movie.objects.annotate(user_collector=Count('num')).order_by('-num')
    movies = movies_paginator(movies, page_number)
    new_list = Movie.objects.order_by('-years')[:8]
    ctx = {"movies": movies, "title": "浏览最多", 'new_list': new_list}
    user_id = request.session.get("user_id")
    if user_id:
        cache_key = USER_CACHE.format(user_id=user_id)
        user_recommend_list = cache.get(cache_key)
        if user_recommend_list is None:
            user_recommend_list = recommend_by_user_id(user_id)
            cache.set(cache_key, user_recommend_list, 60 * 5)
        if user_recommend_list:
            ctx['user_recommend_list'] = user_recommend_list[:3]
    return render(request, "items.html", ctx)

#最新电影
def latest_movie(request):
    movie_list = Movie.objects.order_by("-years")[:10]
    json_movies = [movie.to_dict(fields=['name', 'image_link', 'id', 'years', 'd_rate']) for movie in movie_list]
    return HttpResponse(json.dumps(json_movies), content_type="application/json")


# 某个导演的电影
def director_movie(request, director_name):
    page_number = request.GET.get("page", 1)
    movies = Movie.objects.filter(director=director_name)
    movies = movies_paginator(movies, page_number)
    return render(request, "items.html", {"movies": movies, "title": "{}的电影".format(director_name)})

#修改个人信息
@login_in
def personal(request):
    user = User.objects.get(id=request.session.get("user_id"))

    # 收藏数据分析（用于可视化）
    collect_movies = list(user.movie_set.all().prefetch_related('tags'))
    total_collect = len(collect_movies)
    tag_counter = Counter()
    decade_counter = Counter()
    for m in collect_movies:
        for t in m.tags.all():
            tag_counter[t.name] += 1
        try:
            y = m.years.year
            decade = f"{(y // 10) * 10}s"
            decade_counter[decade] += 1
        except Exception:
            pass

    radar_labels = [name for name, _ in tag_counter.most_common(6)]
    radar_values = [tag_counter[name] for name in radar_labels]

    pie_labels = [name for name, _ in tag_counter.most_common(5)]
    pie_values = [tag_counter[name] for name in pie_labels]
    pie_other = sum(tag_counter.values()) - sum(pie_values)
    if pie_other > 0:
        pie_labels.append("其他")
        pie_values.append(pie_other)

    def _decade_key(k: str):
        try:
            return int(k[:4])
        except Exception:
            return 0

    bar_items = sorted(decade_counter.items(), key=lambda x: _decade_key(x[0]))
    bar_labels = [k for k, _ in bar_items]
    bar_values = [v for _, v in bar_items]

    collect_analysis_json = json.dumps(
        {
            "total": total_collect,
            "radar": {"labels": radar_labels, "values": radar_values},
            "pie": {"labels": pie_labels, "values": pie_values},
            "bar": {"labels": bar_labels, "values": bar_values},
        },
        ensure_ascii=False,
    )
    personal_recommend_list = _build_item_recommend_list(user_id=user.id, limit=3)
    base_context = {
        "title": "我的信息",
        "user": user,
        "collect_analysis_json": collect_analysis_json,
        "sidebar_recommend_title": "你可能喜欢",
        "sidebar_recommend_api_url": "/item_recommend/",
        "sidebar_recommend_list": personal_recommend_list,
    }

    if request.method == "POST":
        old_password = user.password
        form = Edit(instance=user, data=request.POST, files=request.FILES)
        if form.is_valid():
            obj = form.save(commit=False)
            # 密码为空则不覆盖
            if not form.cleaned_data.get("password"):
                obj.password = old_password
            obj.save()
            request.session['name'] = obj.username
            # 重新获取用户对象以获取更新后的头像
            user = User.objects.get(id=request.session.get("user_id"))
            form = Edit(instance=user)
            base_context.update({
                "message": "修改成功!",
                "form": form,
                "user": user,
                "sidebar_recommend_list": _build_item_recommend_list(user_id=user.id, limit=3),
            })
            return render(
                request, "personal.html", base_context
            )
        else:
            base_context.update({"message": "修改失败", "form": form})
            return render(
                request, "personal.html", base_context
            )
    form = Edit(instance=user)
    base_context["form"] = form
    return render(request, "personal.html", base_context)


@login_in
@csrf_exempt
def choose_tags(request):
    tags_name = json.loads(request.body)
    user_id = request.session.get('user_id')
    for tag_name in tags_name:
        tag = Tags.objects.filter(name=tag_name.strip()).first()
        if tag is None:
            continue
        UserTagPrefer.objects.update_or_create(
            tag_id=tag.id,
            user_id=user_id,
            defaults={"score": 5},
        )
    request.session.pop('new', None)
    request.session.pop('new_username', None)
    cache.delete(USER_CACHE.format(user_id=user_id))
    cache.delete(ITEM_CACHE.format(user_id=user_id))
    return redirect(reverse("index"))


@login_in
# 给电影进行评论
def make_comment(request, movie_id):
    user = User.objects.get(id=request.session.get("user_id"))
    movie = Movie.objects.get(id=movie_id)
    comment = request.POST.get("comment", "").strip()
    if comment:
        Comment.objects.create(user=user, movie=movie, content=comment)
    return redirect(reverse("movie", args=(movie_id,)))


def _is_ajax(request):
    """判断是否为 AJAX 请求（jQuery 会发 X-Requested-With）。"""
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or request.META.get("HTTP_X_REQUESTED_WITH") == "XMLHttpRequest"
    )


@login_in
# 回复评论（支持 AJAX：返回 JSON 不跳转，否则跳回电影页）
def reply_comment(request, movie_id, comment_id):
    content = request.POST.get("content", "").strip()
    is_ajax = _is_ajax(request)
    if not content:
        if is_ajax:
            return JsonResponse({"ok": False, "msg": "回复内容不能为空"})
        return redirect(reverse("movie", args=(movie_id,)))
    comment_obj = get_object_or_404(Comment, pk=comment_id)
    if comment_obj.movie_id != int(movie_id):
        if is_ajax:
            return JsonResponse({"ok": False, "msg": "评论不属于该电影"})
        return redirect(reverse("movie", args=(movie_id,)))
    user = User.objects.get(id=request.session.get("user_id"))
    reply = CommentReply.objects.create(comment=comment_obj, user=user, content=content)
    if is_ajax:
        return JsonResponse({
            "ok": True,
            "reply": {
                "username": user.username,
                "content": reply.content,
                "create_time": reply.create_time.strftime("%Y年%m月%d日 %H:%M"),
            },
        })
    return redirect(reverse("movie", args=(movie_id,)))


@login_in
# 展示我的评论的地方
def my_comments(request):
    user = User.objects.get(id=request.session.get("user_id"))
    comments = user.comment_set.all()
    print('comment:', comments)
    return render(request, "my_comment.html", {"item": comments})


# 给评论点赞（AJAX 时返回 JSON 不跳转，避免返回需点两次）
@login_in
def like_comment(request, comment_id, movie_id):
    user_id = request.session.get("user_id")
    LikeComment.objects.get_or_create(user_id=user_id, comment_id=comment_id)
    count = LikeComment.objects.filter(comment_id=comment_id).count()
    if _is_ajax(request):
        return JsonResponse({"ok": True, "liked": True, "count": count})
    return redirect(reverse("movie", args=(movie_id,)))


# 取消点赞（AJAX 时返回 JSON 不跳转）
@login_in
def unlike_comment(request, comment_id, movie_id):
    user_id = request.session.get("user_id")
    LikeComment.objects.filter(user_id=user_id, comment_id=comment_id).delete()
    count = LikeComment.objects.filter(comment_id=comment_id).count()
    if _is_ajax(request):
        return JsonResponse({"ok": True, "liked": False, "count": count})
    return redirect(reverse("movie", args=(movie_id,)))


@login_in
def delete_comment(request, comment_id):
    Comment.objects.get(pk=comment_id).delete()
    return redirect(reverse("my_comments"))


@login_in
# 给电影打分 在打分的时候清除缓存
def score(request, movie_id):
    user_id = request.session.get("user_id")
    # user = User.objects.get(id=user_id)
    movie = Movie.objects.get(id=movie_id)
    score = float(request.POST.get("score"))
    get, created = Rate.objects.get_or_create(user_id=user_id, movie=movie, defaults={"mark": score})
    if created:
        for tag in movie.tags.all():
            prefer, created = UserTagPrefer.objects.get_or_create(user_id=user_id, tag=tag, defaults={'score': score})
            if not created:
                # 更新分数
                prefer.score += (score - 3)
                prefer.save()
        print('create data')
        # 清理缓存
        user_cache = USER_CACHE.format(user_id=user_id)
        item_cache = ITEM_CACHE.format(user_id=user_id)
        cache.delete(user_cache)
        cache.delete(item_cache)
        print('cache deleted')
    return redirect(reverse("movie", args=(movie_id,)))

#我的评分
@login_in
def my_rate(request):
    user = User.objects.get(id=request.session.get("user_id"))
    rate = user.rate_set.all()
    return render(request, "my_rate.html", {"item": rate})


def delete_rate(request, rate_id):
    rate = Rate.objects.filter(pk=rate_id).first()
    if rate is not None:
        user_id = rate.user_id
        rate.delete()
        cache.delete(USER_CACHE.format(user_id=user_id))
        cache.delete(ITEM_CACHE.format(user_id=user_id))
    return redirect(reverse("my_rate"))

#收藏电影
@login_in
def collect(request, movie_id):
    user = User.objects.get(id=request.session.get("user_id"))
    movie = Movie.objects.get(id=movie_id)
    movie.collect.add(user)
    movie.save()
    return redirect(reverse("movie", args=(movie_id,)))

#取消收藏电影
@login_in
def decollect(request, movie_id):
    user = User.objects.get(id=request.session.get("user_id"))
    movie = Movie.objects.get(id=movie_id)
    movie.collect.remove(user)
    # movie.rate_set.count()
    movie.save()
    return redirect(reverse("movie", args=(movie_id,)))

#我的收藏
@login_in
def mycollect(request):
    user = User.objects.get(id=request.session.get("user_id"))
    movie = user.movie_set.all()
    return render(request, "mycollect.html", {"item": movie})

#基于用户推荐
def user_recommend(request):
    # 未登录用户不返回推荐
    user_id = request.session.get("user_id")
    if user_id is None:
        return HttpResponse(json.dumps([]), content_type="application/json")
    
    cache_key = USER_CACHE.format(user_id=user_id)
    movie_list = cache.get(cache_key)
    if movie_list is None:
        movie_list = recommend_by_user_id(user_id)
        cache.set(cache_key, movie_list, 60 * 5)
        print('设置缓存')
    else:
        print('缓存命中!')

    json_movies = [movie.to_dict(fields=['name', 'image_link', 'id', 'years', 'd_rate']) for movie in movie_list]
    random.shuffle(json_movies)
    return HttpResponse(json.dumps(json_movies[:3]), content_type="application/json")

#基于物品推荐
def item_recommend(request):
    user_id = request.session.get("user_id")
    movie_id = request.GET.get("movie_id")

    # 电影详情页相关推荐：无论是否登录，都按“当前电影”做相关推荐（优先使用标签/热度）
    if movie_id:
        try:
            mid = int(movie_id)
            current_movie = Movie.objects.get(id=mid)
        except Exception:
            return HttpResponse(json.dumps([]), content_type="application/json")

        tags = list(current_movie.tags.all())
        if tags:
            movie_list = list(
                Movie.objects.filter(tags__in=tags)
                .exclude(id=current_movie.id)
                .distinct()
                .order_by("-num")[:30]
            )
        else:
            movie_list = []

        # 不足则用热度补齐
        if len(movie_list) < 15:
            exist_ids = [m.id for m in movie_list] + [current_movie.id]
            fix = list(Movie.objects.exclude(id__in=exist_ids).order_by("-num")[: (15 - len(movie_list))])
            movie_list.extend(fix)

    # 兼容其它地方调用：无 movie_id 时，登录用户走原有“基于用户的物品推荐”，未登录按热度
    else:
        if user_id is not None:
            cache_key = ITEM_CACHE.format(user_id=user_id)
            movie_list = cache.get(cache_key)
            if movie_list is None:
                movie_list = recommend_by_item_id(user_id)
                cache.set(cache_key, movie_list, 60 * 5)
                print('设置缓存')
            else:
                print('缓存命中!')
        else:
            movie_list = Movie.objects.order_by("-num")[:15]

    json_movies = [movie.to_dict(fields=['name', 'image_link', 'id', 'years', 'd_rate']) for movie in movie_list]
    random.shuffle(json_movies)
    return HttpResponse(json.dumps(json_movies[:3]), content_type="application/json")


def movie(request, movie_id):
    movie = Movie.objects.get(pk=movie_id)
    movie.num += 1
    movie.save()
    comments = movie.comment_set.order_by("-create_time")
    user_id = request.session.get("user_id")
    movie_rate = Rate.objects.filter(movie=movie).all().aggregate(Avg('mark'))
    if movie_rate:
        movie_rate = movie_rate['mark__avg']
    else:
        movie_rate = 0
    new_list = Movie.objects.order_by('-years')[:8]
    user_recommend_list = None
    user_rate = None
    user = None
    is_collect = None
    if user_id is not None:
        user_rate = Rate.objects.filter(movie=movie, user_id=user_id).first()
        user = User.objects.get(pk=user_id)
        is_collect = movie.collect.filter(id=user_id).first()
        cache_key = USER_CACHE.format(user_id=user_id)
        user_recommend_list = cache.get(cache_key)
        if user_recommend_list is None:
            user_recommend_list = recommend_by_user_id(user_id)
            cache.set(cache_key, user_recommend_list, 60 * 5)
        if user_recommend_list:
            user_recommend_list = user_recommend_list[:3]

    item_recommend_title = "基于物品的个性化推荐" if user_id is not None else "此部电影相关推荐"
    item_recommend_list = _build_item_recommend_list(
        user_id=user_id,
        current_movie=movie,
        limit=3,
    )

    return render(request, "movie.html", locals())


def item_recommend(request):
    user_id = request.session.get("user_id")
    movie_id = request.GET.get("movie_id")
    current_movie = None

    if movie_id:
        try:
            current_movie = Movie.objects.get(id=int(movie_id))
        except Exception:
            return HttpResponse(json.dumps([]), content_type="application/json")

    movie_list = _build_item_recommend_list(
        user_id=user_id,
        current_movie=current_movie,
        limit=15,
    )

    json_movies = [movie.to_dict(fields=['name', 'image_link', 'id', 'years', 'd_rate']) for movie in movie_list]
    random.shuffle(json_movies)
    return HttpResponse(json.dumps(json_movies[:3]), content_type="application/json")


def _pick_refresh_movies(movie_list, limit=3, pool_size=9):
    movie_list = list(movie_list or [])
    if len(movie_list) <= limit:
        return movie_list[:limit]

    pool = movie_list[: max(limit, pool_size)]
    if len(pool) <= limit:
        return pool[:limit]

    selected = random.sample(pool, limit)
    selected_ids = {movie.id for movie in selected}
    return [movie for movie in pool if movie.id in selected_ids][:limit]


def _recommend_json_response(movie_list, limit=3, pool_size=9):
    picked_movies = _pick_refresh_movies(movie_list, limit=limit, pool_size=pool_size)
    json_movies = [
        movie.to_dict(fields=["name", "image_link", "id", "years", "d_rate"])
        for movie in picked_movies
    ]
    response = HttpResponse(json.dumps(json_movies), content_type="application/json")
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


def user_recommend(request):
    user_id = request.session.get("user_id")
    if user_id is None:
        response = HttpResponse(json.dumps([]), content_type="application/json")
        response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return response

    cache_key = USER_CACHE.format(user_id=user_id)
    movie_list = cache.get(cache_key)
    if movie_list is None:
        movie_list = recommend_by_user_id(user_id)
        cache.set(cache_key, movie_list, 60 * 5)
        print("设置缓存")
    else:
        print("缓存命中!")

    return _recommend_json_response(movie_list, limit=3, pool_size=9)


def movie(request, movie_id):
    movie = Movie.objects.get(pk=movie_id)
    movie.num += 1
    movie.save()
    comments = movie.comment_set.order_by("-create_time")
    user_id = request.session.get("user_id")
    movie_rate = Rate.objects.filter(movie=movie).all().aggregate(Avg("mark"))
    if movie_rate:
        movie_rate = movie_rate["mark__avg"]
    else:
        movie_rate = 0
    new_list = Movie.objects.order_by("-years")[:8]
    user_recommend_list = []
    user_rate = None
    user = None
    is_collect = None
    if user_id is not None:
        user_rate = Rate.objects.filter(movie=movie, user_id=user_id).first()
        user = User.objects.get(pk=user_id)
        is_collect = movie.collect.filter(id=user_id).first()
        cache_key = USER_CACHE.format(user_id=user_id)
        user_recommend_list = cache.get(cache_key)
        if user_recommend_list is None:
            user_recommend_list = recommend_by_user_id(user_id)
            cache.set(cache_key, user_recommend_list, 60 * 5)

    sidebar_recommend_title = "你可能喜欢"
    sidebar_recommend_api_url = "/item_recommend/?movie_id={}".format(movie.id)
    sidebar_recommend_list = []
    if user_id is not None:
        sidebar_recommend_list = _build_item_recommend_list(
            user_id=user_id,
            current_movie=movie,
            limit=3,
        )

    main_recommend_title = "喜欢这部电影的人还喜欢"
    main_recommend_api_url = "/user_recommend/"
    main_recommend_list = list(user_recommend_list[:3]) if user_recommend_list else []

    return render(request, "movie.html", locals())


def item_recommend(request):
    user_id = request.session.get("user_id")
    if user_id is None:
        response = HttpResponse(json.dumps([]), content_type="application/json")
        response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return response

    current_movie = None
    movie_id = request.GET.get("movie_id")
    if movie_id:
        try:
            current_movie = Movie.objects.get(id=int(movie_id))
        except Exception:
            current_movie = None

    movie_list = _build_item_recommend_list(
        user_id=user_id,
        current_movie=current_movie,
        limit=15,
    )

    return _recommend_json_response(movie_list, limit=3, pool_size=9)
