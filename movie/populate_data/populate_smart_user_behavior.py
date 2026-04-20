"""
智能模拟用户行为脚本
根据电影热度来分配收藏和评分，而不是完全随机
热度高的电影更容易被收藏和评分
"""
import os
import random
import math
import sys

import django

# 允许从任意工作目录运行：把项目根目录加入 sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "movierecomend.settings")

django.setup()

from movie.models import *
from django.db.models import Count, Avg

strs = 'abcdefghijklmnopqrstuvwxyz0123456789'


def random_user_name(length=8):
    """随机生成用户名"""
    return 'user_' + ''.join(random.choices(strs, k=length))


def calculate_movie_popularity(movie):
    """
    计算电影热度分数
    综合考虑：浏览量(num)、收藏数、豆瓣评分、评分人数
    """
    # 浏览量权重
    view_score = math.log(movie.num + 1) * 0.3
    
    # 收藏数权重
    collect_count = movie.collect.count()
    collect_score = math.log(collect_count + 1) * 0.3
    
    # 豆瓣评分权重（转换为0-5分制）
    try:
        d_rate_value = float(movie.d_rate) if movie.d_rate else 0
        d_rate_score = d_rate_value * 0.3
    except:
        d_rate_score = 0
    
    # 评分人数权重
    rate_count = movie.rate_set.count()
    rate_score = math.log(rate_count + 1) * 0.1
    
    total_score = view_score + collect_score + d_rate_score + rate_score
    return total_score


def get_movie_weights():
    """
    获取所有电影及其热度权重
    返回: [(movie, weight), ...]
    """
    movies = Movie.objects.all()
    movie_weights = []
    
    for movie in movies:
        popularity = calculate_movie_popularity(movie)
        # 确保最小权重，避免为0
        weight = max(popularity, 0.1)
        movie_weights.append((movie, weight))
    
    return movie_weights


def weighted_random_choice(items_with_weights):
    """
    根据权重随机选择
    items_with_weights: [(item, weight), ...]
    """
    total_weight = sum(weight for _, weight in items_with_weights)
    r = random.uniform(0, total_weight)
    cumulative = 0
    
    for item, weight in items_with_weights:
        cumulative += weight
        if r <= cumulative:
            return item
    
    # 如果出错，返回第一个
    return items_with_weights[0][0]


def populate_users(num_users=50):
    """创建模拟用户"""
    created_count = 0
    for i in range(num_users):
        username = random_user_name()
        user, created = User.objects.get_or_create(
            username=username,
            defaults={
                'password': '123456',  # 统一密码方便测试
                'email': username + '@example.com'
            }
        )
        if created:
            created_count += 1
            print(f'创建用户: {username}')
    print(f'共创建 {created_count} 个新用户')
    return created_count


def populate_smart_ratings(num_ratings=500):
    """
    智能生成评分：热度高的电影更容易被评分
    """
    users = list(User.objects.all())
    if not users:
        print('没有用户，请先创建用户')
        return
    
    movie_weights = get_movie_weights()
    if not movie_weights:
        print('没有电影数据')
        return
    
    created_count = 0
    for i in range(num_ratings):
        # 随机选择一个用户
        user = random.choice(users)
        
        # 根据权重选择电影（热度高的更容易被选中）
        movie = weighted_random_choice(movie_weights)
        
        # 避免重复评分
        if Rate.objects.filter(user=user, movie=movie).exists():
            continue
        
        # 评分：热度高的电影评分倾向于更高
        popularity = calculate_movie_popularity(movie)
        # 根据热度调整评分分布
        if popularity > 5:
            # 高热度电影，评分倾向于4-5分
            mark = random.choices([4.0, 4.5, 5.0], weights=[2, 3, 5])[0]
        elif popularity > 3:
            # 中等热度，评分3-5分
            mark = random.choices([3.0, 3.5, 4.0, 4.5, 5.0], weights=[1, 2, 3, 3, 2])[0]
        else:
            # 低热度，评分1-4分
            mark = random.choices([1.0, 2.0, 2.5, 3.0, 3.5, 4.0], weights=[2, 2, 2, 3, 2, 1])[0]
        
        rate, created = Rate.objects.get_or_create(
            user=user,
            movie=movie,
            defaults={"mark": mark}
        )
        
        if created:
            created_count += 1
            # 更新用户标签偏好
            for tag in movie.tags.all():
                prefer, created = UserTagPrefer.objects.get_or_create(
                    user_id=user.id,
                    tag=tag,
                    defaults={'score': mark}
                )
                if not created:
                    prefer.score += (mark - 3)
                    prefer.save()
        
        if (i + 1) % 100 == 0:
            print(f'已生成 {i + 1} 个评分，新创建 {created_count} 个')
    
    print(f'共创建 {created_count} 个新评分')


def populate_smart_collects(num_collects=300):
    """
    智能生成收藏：热度高的电影更容易被收藏
    """
    users = list(User.objects.all())
    if not users:
        print('没有用户，请先创建用户')
        return
    
    movie_weights = get_movie_weights()
    if not movie_weights:
        print('没有电影数据')
        return
    
    created_count = 0
    for i in range(num_collects):
        # 随机选择一个用户
        user = random.choice(users)
        
        # 根据权重选择电影（热度高的更容易被选中）
        movie = weighted_random_choice(movie_weights)
        
        # 避免重复收藏
        if movie.collect.filter(id=user.id).exists():
            continue
        
        movie.collect.add(user)
        created_count += 1
        
        if (i + 1) % 100 == 0:
            print(f'已生成 {i + 1} 个收藏，新创建 {created_count} 个')
    
    print(f'共创建 {created_count} 个新收藏')


if __name__ == '__main__':
    print('=' * 50)
    print('开始智能模拟用户行为')
    print('=' * 50)
    
    # 1. 创建用户
    print('\n1. 创建模拟用户...')
    populate_users(50)
    
    # 2. 生成评分（根据热度）
    print('\n2. 生成智能评分...')
    populate_smart_ratings(500)
    
    # 3. 生成收藏（根据热度）
    print('\n3. 生成智能收藏...')
    populate_smart_collects(300)
    
    print('\n' + '=' * 50)
    print('完成！')
    print('=' * 50)
