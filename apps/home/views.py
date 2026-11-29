from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from apps.shared.selectors import activity_for_home, attention_for_home, organizations_for_home


@login_required
def home_view(request):
    """Home dashboard: attention to-dos, recent activity, and organization cards."""
    context = {
        "organizations": organizations_for_home(request.user),
        "attention": attention_for_home(request.user),
        "activity": activity_for_home(request.user),
        "show_attention": True,
        "home_state": "ready",
    }
    return render(request, "home/home.html", context)


@login_required
def attention_all_view(request):
    """Full list of cross-organization items needing the user's attention."""
    items = attention_for_home(request.user, limit=None)
    return render(request, "home/attention_all.html", {"attention": items})


@login_required
def activity_all_view(request):
    """Full recent activity feed across all organizations the user belongs to."""
    feed = activity_for_home(request.user, limit=100)
    return render(request, "home/activity_all.html", {"activity": feed})
