from django.shortcuts import redirect


class LoginRequiredMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        protected_paths = [
            "/cart/",
            "/accounts/profile/",
        ]

        if request.path in protected_paths:
            if not request.user.is_authenticated:
                return redirect("/accounts/login/")

        response = self.get_response(request)
        return response