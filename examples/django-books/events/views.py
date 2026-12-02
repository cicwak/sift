from django.http import JsonResponse


def reading_club(request):
    return JsonResponse({"topic": "Космос в литературе", "weekday": "суббота"})
