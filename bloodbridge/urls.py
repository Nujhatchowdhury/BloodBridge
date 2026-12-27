from django.contrib import admin
from django.urls import path
from blood_donations import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.home, name="home"),
    path("api/requests/", views.requests_api, name="requests_api"),
    path("register/", views.register, name="register"),
    path("register/donor/", views.register, {"role": "donor"}, name="register_donor"),
    path("register/receiver/", views.register, {"role": "receiver"}, name="register_receiver"),
    path("login/", views.donor_login, name="login"),
    path("dashboard/", views.donor_dashboard, name="dashboard"),
    path("request-blood/", views.request_blood, name="request_blood"),
    path("dashboard/availability/", views.set_availability, name="set_availability"),
    path("dashboard/emergencies/", views.emergency_alerts, name="emergency_alerts"),
    path("dashboard/tracking/", views.tracking_updates, name="tracking_updates"),
    path("dashboard/cancel/<int:request_id>/", views.cancel_request, name="cancel_request"),
    path("dashboard/respond/<int:alert_id>/", views.respond_to_request, name="respond_to_request"),
    path("dashboard/decline/<int:alert_id>/", views.decline_request, name="decline_request"),
    path("dashboard/select/<int:alert_id>/", views.select_donor, name="select_donor"),
    path("dashboard/unselect/<int:alert_id>/", views.unselect_donor, name="unselect_donor"),
    path("dashboard/report/<int:alert_id>/", views.report_donation, name="report_donation"),
    path("dashboard/review-receiver/<int:alert_id>/", views.review_receiver, name="review_receiver"),
    path("dashboard/confirm/<int:alert_id>/", views.confirm_donation, name="confirm_donation"),
    path("dashboard/review/<int:donation_id>/", views.review_donation, name="review_donation"),
    path("logout/", views.donor_logout, name="logout"),
    path("verify-email/", views.verify_email, name="verify_email"),
    path("verify-email/resend/", views.resend_verification_code, name="resend_verification_code"),
    path("api/health/", views.health, name="health"),
]
