# -*- coding:utf-8 -*-
import os
import operator
from math import pow, sqrt

os.environ["DJANGO_SETTINGS_MODULE"] = "movie.settings"

import django

django.setup()

from django.db.models import Count, Q, Subquery

from movie.models import Movie, Rate, Tags, User, UserTagPrefer


TAG_SCORE_WEIGHTS = {
    "\u5267\u60c5": 0.25,
}

ITEM_IGNORED_TAG_NAMES = {"\u5267\u60c5"}
ITEM_TAG_POSITION_WEIGHTS = (1.0, 0.75, 0.55, 0.4, 0.28)
ITEM_TAG_TAIL_WEIGHT = 0.18
ITEM_EXACT_MATCH_SCORE = 100.0
ITEM_NEAR_MATCH_SCORE = 60.0


def _get_user_prefer_tag_ids(user_id, limit=None, ignored_tag_names=None):
    ignored_tag_names = set(ignored_tag_names or [])
    prefer_rows = list(
        UserTagPrefer.objects.filter(user_id=user_id, score__gt=0).values_list(
            "tag_id", "tag__name", "score"
        )
    )
    prefer_rows.sort(
        key=lambda row: (row[2] * TAG_SCORE_WEIGHTS.get(row[1], 1.0), row[2]),
        reverse=True,
    )

    tag_ids = []
    seen = set()
    for tag_id, tag_name, _ in prefer_rows:
        if tag_name in ignored_tag_names or tag_id in seen:
            continue
        seen.add(tag_id)
        tag_ids.append(tag_id)

    if limit is not None:
        return tag_ids[:limit]
    return tag_ids


def _get_item_tag_position_weight(index):
    if index < len(ITEM_TAG_POSITION_WEIGHTS):
        return ITEM_TAG_POSITION_WEIGHTS[index]
    return ITEM_TAG_TAIL_WEIGHT


def _get_feedback_weight(mark):
    mark = float(mark)
    if mark >= 5:
        return 2.0
    if mark >= 4:
        return 1.0
    if mark <= 1:
        return -2.0
    if mark <= 2:
        return -1.0
    return 0.0


def _get_ordered_movie_tags(movie_id):
    through_model = Movie.tags.through
    tag_relations = through_model.objects.filter(movie_id=movie_id).order_by("id")
    tag_ids = [relation.tags_id for relation in tag_relations]
    tag_map = Tags.objects.in_bulk(tag_ids)
    return [tag_map[tag_id] for tag_id in tag_ids if tag_id in tag_map]


def _get_non_plot_tag_ids(movie_id, cache_map=None):
    if cache_map is not None and movie_id in cache_map:
        return cache_map[movie_id]

    tag_ids = [
        tag.id
        for tag in _get_ordered_movie_tags(movie_id)
        if tag.name not in ITEM_IGNORED_TAG_NAMES
    ]
    if cache_map is not None:
        cache_map[movie_id] = tag_ids
    return tag_ids


def _get_tag_match_type_and_score(movie1_id, movie2_id, tag_cache=None):
    movie1_tag_ids = _get_non_plot_tag_ids(movie1_id, cache_map=tag_cache)
    movie2_tag_ids = _get_non_plot_tag_ids(movie2_id, cache_map=tag_cache)
    if not movie1_tag_ids or not movie2_tag_ids:
        return None, 0.0

    movie1_tag_set = set(movie1_tag_ids)
    movie2_tag_set = set(movie2_tag_ids)
    shared_tag_ids = movie1_tag_set & movie2_tag_set

    # 只共享 0/1 个标签时，直接视为不相似，不参与推荐。
    if len(shared_tag_ids) < 2:
        return None, 0.0

    different_tag_count = len(movie1_tag_set ^ movie2_tag_set)
    if different_tag_count == 0:
        match_type = "exact"
        base_score = ITEM_EXACT_MATCH_SCORE
    elif different_tag_count <= 2:
        # 对集合来说，对称差 <= 2 表示“至多只有一个标签不同/多一个少一个”。
        match_type = "near"
        base_score = ITEM_NEAR_MATCH_SCORE
    else:
        return None, 0.0

    movie1_positions = {tag_id: index for index, tag_id in enumerate(movie1_tag_ids)}
    movie2_positions = {tag_id: index for index, tag_id in enumerate(movie2_tag_ids)}
    position_score = sum(
        _get_item_tag_position_weight(min(movie1_positions[tag_id], movie2_positions[tag_id]))
        for tag_id in shared_tag_ids
    )
    score = base_score + len(shared_tag_ids) * 10 + position_score
    return match_type, score


def _get_item_prefer_tag_ids(user_id, limit=None):
    tag_scores = {}
    rated_movies = Rate.objects.filter(user_id=user_id).values_list("movie_id", "mark")

    for movie_id, mark in rated_movies:
        feedback = mark - 3
        if feedback == 0:
            continue

        ordered_tags = [
            tag for tag in _get_ordered_movie_tags(movie_id)
            if tag.name not in ITEM_IGNORED_TAG_NAMES
        ]
        for index, tag in enumerate(ordered_tags):
            tag_scores[tag.id] = tag_scores.get(tag.id, 0) + feedback * _get_item_tag_position_weight(index)

    positive_tag_ids = [
        tag_id
        for tag_id, score in sorted(tag_scores.items(), key=lambda item: (item[1], item[0]), reverse=True)
        if score > 0
    ]

    if not positive_tag_ids:
        return _get_user_prefer_tag_ids(
            user_id,
            limit=limit,
            ignored_tag_names=ITEM_IGNORED_TAG_NAMES,
        )

    if limit is not None:
        return positive_tag_ids[:limit]
    return positive_tag_ids


def _get_movie_tag_weights(movie_id):
    tag_weights = {}
    ordered_tags = _get_ordered_movie_tags(movie_id)
    for index, tag in enumerate(ordered_tags):
        if tag.name in ITEM_IGNORED_TAG_NAMES:
            continue
        tag_weights[tag.id] = max(
            tag_weights.get(tag.id, 0),
            _get_item_tag_position_weight(index),
        )
    return tag_weights


def recommend_related_movies(movie_id, k=15, exclude_movie_ids=None):
    exclude_movie_ids = set(exclude_movie_ids or [])
    exclude_movie_ids.add(movie_id)
    current_tag_weights = _get_movie_tag_weights(movie_id)

    if not current_tag_weights:
        return list(
            Movie.objects.exclude(id__in=exclude_movie_ids).order_by("-num")[:k]
        )

    candidates = list(
        Movie.objects.filter(tags__in=current_tag_weights.keys())
        .exclude(id__in=exclude_movie_ids)
        .distinct()
        .order_by("-num")[:120]
    )

    scored_movies = []
    for candidate in candidates:
        candidate_tag_weights = _get_movie_tag_weights(candidate.id)
        shared_tag_ids = set(current_tag_weights) & set(candidate_tag_weights)
        if not shared_tag_ids:
            continue

        overlap_score = sum(
            current_tag_weights[tag_id] * candidate_tag_weights[tag_id]
            for tag_id in shared_tag_ids
        )
        popularity_bonus = min(candidate.num, 500) / 5000
        scored_movies.append((overlap_score + popularity_bonus, candidate))

    scored_movies.sort(key=lambda item: item[0], reverse=True)
    recommend_list = [movie for _, movie in scored_movies[:k]]

    if len(recommend_list) < k:
        used_ids = exclude_movie_ids | {movie.id for movie in recommend_list}
        fix_movies = list(
            Movie.objects.filter(tags__in=current_tag_weights.keys())
            .exclude(id__in=used_ids)
            .distinct()
            .order_by("-num")[: (k - len(recommend_list))]
        )
        recommend_list.extend(fix_movies)

    if len(recommend_list) < k:
        used_ids = exclude_movie_ids | {movie.id for movie in recommend_list}
        fix_movies = list(
            Movie.objects.exclude(id__in=used_ids)
            .order_by("-num")[: (k - len(recommend_list))]
        )
        recommend_list.extend(fix_movies)

    return recommend_list[:k]


class UserCf:
    def __init__(self, all_user):
        self.all_user = all_user

    def getItems(self, username1, username2):
        return self.all_user[username1], self.all_user[username2]

    def pearson(self, user1, user2):
        sum_xy = 0.0
        n = 0
        sum_x = 0.0
        sum_y = 0.0
        sumX2 = 0.0
        sumY2 = 0.0
        for movie1, score1 in user1.items():
            if movie1 in user2.keys():
                n += 1
                sum_xy += score1 * user2[movie1]
                sum_x += score1
                sum_y += user2[movie1]
                sumX2 += pow(score1, 2)
                sumY2 += pow(user2[movie1], 2)
        if n == 0:
            return 0
        molecule = sum_xy - (sum_x * sum_y) / n
        denominator = sqrt((sumX2 - pow(sum_x, 2) / n) * (sumY2 - pow(sum_y, 2) / n))
        if denominator == 0:
            return 0
        return molecule / denominator

    def nearest_user(self, current_user, n=1):
        distances = {}
        for user, rate_set in self.all_user.items():
            if user != current_user:
                distance = self.pearson(self.all_user[current_user], self.all_user[user])
                distances[user] = distance
        closest_distance = sorted(
            distances.items(), key=operator.itemgetter(1), reverse=True
        )
        print("closest user:", closest_distance[:n])
        return closest_distance[:n]

    def recommend(self, username, n=3):
        recommend = {}
        nearest_user = self.nearest_user(username, n)
        for user, score in dict(nearest_user).items():
            for movies, scores in self.all_user[user].items():
                if movies not in self.all_user[username].keys():
                    if movies not in recommend.keys():
                        recommend[movies] = scores * score
        return sorted(recommend.items(), key=operator.itemgetter(1), reverse=True)


def recommend_by_user_id(user_id):
    user_prefer = _get_user_prefer_tag_ids(user_id)
    current_user = User.objects.get(id=user_id)
    if current_user.rate_set.count() == 0:
        if user_prefer:
            return Movie.objects.filter(tags__in=user_prefer).distinct().order_by("-num")[:15]
        return Movie.objects.order_by("-num")[:15]

    users_rate = Rate.objects.values("user").annotate(mark_num=Count("user")).order_by("-mark_num")
    user_ids = [user_rate["user"] for user_rate in users_rate]
    user_ids.append(user_id)
    users = User.objects.filter(id__in=user_ids)
    all_user = {}
    for user in users:
        rates = user.rate_set.all()
        rate = {}
        if rates:
            for item in rates:
                rate.setdefault(str(item.movie.id), item.mark)
            all_user.setdefault(user.username, rate)
        else:
            all_user.setdefault(user.username, {})

    user_cf = UserCf(all_user=all_user)
    recommend_list = [each[0] for each in user_cf.recommend(current_user.username, 15)]
    movie_map = {str(movie.id): movie for movie in Movie.objects.filter(id__in=recommend_list)}
    movie_list = [movie_map[movie_id] for movie_id in recommend_list if movie_id in movie_map][:15]
    if len(movie_list) < 15:
        fix_list = Movie.objects.filter(~Q(rate__user_id=user_id)).exclude(
            id__in=[movie.id for movie in movie_list]
        ).order_by("-collect")
        for fix in fix_list:
            if fix not in movie_list:
                movie_list.append(fix)
            if len(movie_list) >= 15:
                break
    return movie_list


def similarity(movie1_id, movie2_id):
    movie1_set = Rate.objects.filter(movie_id=movie1_id)
    movie1_sum = movie1_set.count()
    movie2_sum = Rate.objects.filter(movie_id=movie2_id).count()
    common = Rate.objects.filter(
        user_id__in=Subquery(movie1_set.values("user_id")),
        movie=movie2_id,
    ).values("user_id").count()
    if movie1_sum == 0 or movie2_sum == 0:
        return 0
    return common / sqrt(movie1_sum * movie2_sum)


def recommend_by_item_id(user_id, k=15, exclude_movie_ids=None):
    current_user = User.objects.get(id=user_id)
    exclude_movie_ids = set(exclude_movie_ids or [])
    if current_user.rate_set.count() == 0:
        user_prefer = _get_user_prefer_tag_ids(
            user_id,
            ignored_tag_names=ITEM_IGNORED_TAG_NAMES,
        )
        base_queryset = Movie.objects.exclude(id__in=exclude_movie_ids)
        if user_prefer:
            return list(
                base_queryset.filter(tags__in=user_prefer)
                .distinct()
                .order_by("-num")[:k]
            )
        return list(base_queryset.order_by("-num")[:k])

    rated_rows = list(Rate.objects.filter(user_id=user_id).values_list("movie_id", "mark"))
    rated_feedback = []
    positive_tag_ids = set()
    tag_cache = {}

    for movie_id, mark in rated_rows:
        feedback_weight = _get_feedback_weight(mark)
        if feedback_weight == 0:
            continue

        rated_feedback.append((movie_id, feedback_weight))
        if feedback_weight > 0:
            positive_tag_ids.update(_get_non_plot_tag_ids(movie_id, cache_map=tag_cache))

    if not rated_feedback or not positive_tag_ids:
        return list(
            Movie.objects.exclude(rate__user_id=user_id)
            .exclude(id__in=exclude_movie_ids)
            .distinct()
            .order_by("-num")[:k]
        )

    candidate_movies = list(
        Movie.objects.filter(tags__in=positive_tag_ids)
        .exclude(rate__user_id=user_id)
        .exclude(id__in=exclude_movie_ids)
        .distinct()
        .order_by("-num")[:200]
    )

    scored_movies = []
    for candidate in candidate_movies:
        exact_match_count = 0
        near_match_count = 0
        total_score = 0.0
        has_positive_match = False

        for rated_movie_id, feedback_weight in rated_feedback:
            match_type, match_score = _get_tag_match_type_and_score(
                candidate.id,
                rated_movie_id,
                tag_cache=tag_cache,
            )
            if match_score <= 0:
                continue

            total_score += match_score * feedback_weight
            if feedback_weight > 0:
                has_positive_match = True
                if match_type == "exact":
                    exact_match_count += 1
                elif match_type == "near":
                    near_match_count += 1

        if not has_positive_match or total_score <= 0:
            continue

        scored_movies.append(
            (
                exact_match_count,
                near_match_count,
                total_score,
                candidate.num,
                candidate,
            )
        )

    scored_movies.sort(
        key=lambda item: (item[0], item[1], item[2], item[3]),
        reverse=True,
    )
    return [movie for _, _, _, _, movie in scored_movies[:k]]


if __name__ == "__main__":
    similarity(2003, 2008)
    recommend_by_item_id(1)
