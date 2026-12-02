from django.http import JsonResponse

BRANCHES = {"central": "Центральная библиотека", "north": "Северный филиал"}


def branch_list(request):
    return JsonResponse({"branches": BRANCHES})


def opening_hours(request, branch):
    if branch not in BRANCHES:
        return JsonResponse({"error": "Филиал не найден"}, status=404)
    return JsonResponse({"branch": BRANCHES[branch], "opens": "10:00", "closes": "19:00"})
