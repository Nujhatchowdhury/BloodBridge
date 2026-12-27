from django.conf import settings
from django.db import models
from django.utils import timezone

class BloodRequest(models.Model):
    BLOOD_GROUPS = [(group, group) for group in ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")]
    STATUS_CHOICES = [("open", "Open"), ("matched", "Matched"), ("fulfilled", "Fulfilled"), ("cancelled", "Cancelled")]

    blood_group = models.CharField(max_length=3, choices=BLOOD_GROUPS)
    hospital = models.CharField(max_length=180)
    is_emergency = models.BooleanField(default=False)
    bags_requested = models.PositiveSmallIntegerField(default=1)
    requester_name = models.CharField(max_length=150, default="Blood seeker")
    requester_phone = models.CharField(max_length=24, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="blood_requests")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="open")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.blood_group} request at {self.hospital}"


class DonorProfile(models.Model):
    BLOOD_GROUPS = BloodRequest.BLOOD_GROUPS
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="donor_profile")
    age = models.PositiveSmallIntegerField()
    phone = models.CharField(max_length=24, unique=True)
    blood_group = models.CharField(max_length=3, choices=BLOOD_GROUPS)
    is_available = models.BooleanField(default=False)
    email_verified = models.BooleanField(default=False)
    verification_code_hash = models.CharField(max_length=128, blank=True)
    verification_code_expires_at = models.DateTimeField(null=True, blank=True)
    verification_attempts = models.PositiveSmallIntegerField(default=0)
    verification_last_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def display_name(self):
        return (self.user.first_name.split() or ["Donor"])[0]

    def __str__(self):
        return f"{self.user.get_full_name()} ({self.blood_group})"


class ReceiverProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="receiver_profile")
    phone = models.CharField(max_length=24, unique=True)
    blood_group = models.CharField(max_length=3, choices=BloodRequest.BLOOD_GROUPS, blank=True, default="")
    email_verified = models.BooleanField(default=False)
    verification_code_hash = models.CharField(max_length=128, blank=True)
    verification_code_expires_at = models.DateTimeField(null=True, blank=True)
    verification_attempts = models.PositiveSmallIntegerField(default=0)
    verification_last_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.user.get_full_name() or self.user.email


class DonorRequestAlert(models.Model):
    STATUS_CHOICES = [("new", "Awaiting response"), ("responded", "Accepted"), ("dismissed", "Declined")]
    donor = models.ForeignKey(DonorProfile, on_delete=models.CASCADE, related_name="request_alerts")
    blood_request = models.ForeignKey(BloodRequest, on_delete=models.CASCADE, related_name="donor_alerts")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="new")
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    selected_at = models.DateTimeField(null=True, blank=True)
    donor_reported_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["donor", "blood_request"], name="unique_donor_request_alert")]

    def __str__(self):
        return f"{self.donor} — request #{self.blood_request_id}"


class Donation(models.Model):
    alert = models.OneToOneField(DonorRequestAlert, on_delete=models.CASCADE, related_name="donation")
    confirmed_at = models.DateTimeField(auto_now_add=True)
    donated_on = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ["-confirmed_at"]

    def __str__(self):
        return f"Donation for request #{self.alert.blood_request_id}"


class DonationReview(models.Model):
    donation = models.ForeignKey(Donation, on_delete=models.CASCADE, related_name="reviews")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField(blank=True, max_length=500)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["donation", "reviewer"], name="unique_donation_reviewer")]

    def __str__(self):
        return f"{self.rating} stars for donation #{self.donation_id}"


class ReceiverStarReview(models.Model):
    alert = models.OneToOneField(DonorRequestAlert, on_delete=models.CASCADE, related_name="receiver_star_review")
    rating = models.PositiveSmallIntegerField()
    updated_at = models.DateTimeField(auto_now=True)
