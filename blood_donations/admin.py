from django.contrib import admin
from .models import BloodRequest, DonorProfile, ReceiverProfile, DonorRequestAlert

@admin.register(BloodRequest)
class BloodRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "blood_group", "hospital", "status", "created_at")
    list_filter = ("blood_group", "status")
    search_fields = ("hospital",)

@admin.register(DonorProfile)
class DonorProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "age", "phone", "blood_group", "email_verified")
    list_filter = ("blood_group", "email_verified")
    search_fields = ("user__email", "user__first_name", "phone")


@admin.register(DonorRequestAlert)
class DonorRequestAlertAdmin(admin.ModelAdmin):
    list_display = ("id", "donor", "blood_request", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("donor__user__email", "blood_request__requester_name", "blood_request__hospital")


@admin.register(ReceiverProfile)
class ReceiverProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "phone", "blood_group", "email_verified", "created_at")
    list_filter = ("blood_group", "email_verified")
    search_fields = ("user__email", "user__first_name", "phone")
    exclude = ("verification_code_hash", "verification_code_expires_at", "verification_attempts", "verification_last_sent_at")
