from .models import DashboardSetting


def dashboard_shell(request):
    if not request.path.startswith("/control/"):
        return {}

    return {"dashboard_shell_settings": DashboardSetting.get_solo()}
