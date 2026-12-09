from django.shortcuts import redirect


class LoginRequiredMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        print("🔥 Middleware running:", request.path)

        protected_paths = [
            "/cart/",
            "/accounts/profile/",
        ]

        if request.path in protected_paths:
            print("🔒 Protected path:", request.path)
            print("👤 User:", request.user)

            if not request.user.is_authenticated:
                print("❌ User not logged in → redirecting")

                return redirect("/accounts/login/")

        response = self.get_response(request)

        print("✅ Response returned:", request.path)

        return response