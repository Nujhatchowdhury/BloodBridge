import json
import hashlib
import re
import secrets
import uuid
from datetime import date, timedelta
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Count, Q, Prefetch, Avg, F
from django.conf import settings
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, get_object_or_404
from django.utils import timezone
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods
from .models import BloodRequest, DonorProfile, ReceiverProfile, DonorRequestAlert, Donation, DonationReview, ReceiverStarReview
from .hospitals import SYLHET_HOSPITALS


def account_profile(user):
    if not user or not user.is_authenticated:
        return None
    return getattr(user, "donor_profile", None) or getattr(user, "receiver_profile", None)


def profile_for_user_id(user_id):
    return (DonorProfile.objects.select_related("user").filter(user_id=user_id).first()
            or ReceiverProfile.objects.select_related("user").filter(user_id=user_id).first())


def home(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "index.html", {"account_profile": account_profile(request.user), "hospitals": SYLHET_HOSPITALS})


@login_required
def request_blood(request):
    profile = account_profile(request.user)
    if not isinstance(profile, ReceiverProfile) or not profile.email_verified:
        return redirect("dashboard")
    return render(request, "request_blood.html", {
        "account_profile": profile, "hospitals": SYLHET_HOSPITALS,
    })


@require_http_methods(["GET", "POST"])
def requests_api(request):
    if request.method == "GET":
        profile = account_profile(request.user)
        if not profile or not profile.email_verified:
            return JsonResponse({"error": "Sign in to view requests."}, status=403)
        if isinstance(profile, DonorProfile):
            requests = BloodRequest.objects.filter(
                blood_group=profile.blood_group, status__in=["open", "matched"],
                created_by__receiver_profile__email_verified=True,
            )[:100]
        else:
            requests = BloodRequest.objects.filter(created_by=request.user)[:100]
        return JsonResponse({"requests": [{
            "id": item.id,
            "blood_group": item.blood_group,
            "hospital": item.hospital,
            "status": item.status,
            "bags_requested": item.bags_requested,
            "created_at": item.created_at.isoformat(),
        } for item in requests]})

    if request.content_type == "application/json":
        try:
            data = json.loads(request.body or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "Request body must be valid JSON."}, status=400)
    else:
        data = request.POST
    if not isinstance(data, (dict,)) and not hasattr(data, "get"):
        return JsonResponse({"error": "Request body must be an object."}, status=400)

    blood_group = str(data.get("blood_group", "")).upper().strip()
    hospital = str(data.get("hospital", "")).strip()
    bags = str(data.get("bags_requested", "1"))
    if bags not in ("1", "2", "3"):
        return JsonResponse({"error": "Choose 1, 2, or 3 bags."}, status=400)
    profile = account_profile(request.user)
    if not isinstance(profile, ReceiverProfile) or not profile.email_verified:
        return JsonResponse({"error": "Sign in to a verified receiver account to request blood."}, status=403)
    valid_groups = {choice[0] for choice in BloodRequest.BLOOD_GROUPS}
    if blood_group not in valid_groups:
        return JsonResponse({"error": "Choose a valid blood group."}, status=400)
    if hospital not in SYLHET_HOSPITALS:
        return JsonResponse({"error": "Choose a hospital from the Sylhet list."}, status=400)
    requester_name = str(data.get("requester_name", "")).strip()
    requester_phone = str(data.get("requester_phone", "")).strip()
    is_emergency = data.get("is_emergency") in (True, "1", "true", "on")
    if request.user.is_authenticated:
        requester_name = requester_name or request.user.first_name
        requester_phone = requester_phone or (profile.phone if profile else "")
    if not requester_name or len(requester_name) > 150:
        return JsonResponse({"error": "Enter the requester's name (up to 150 characters)."}, status=400)
    if not re.fullmatch(r"[+0-9() .-]{7,24}", requester_phone):
        return JsonResponse({"error": "Enter a valid contact phone number."}, status=400)

    item = BloodRequest.objects.create(
        blood_group=blood_group,
        hospital=hospital,
        bags_requested=int(bags),
        is_emergency=is_emergency,
        requester_name=requester_name,
        requester_phone=requester_phone,
        created_by=request.user if request.user.is_authenticated else None,
    )
    matching_donors = DonorProfile.objects.filter(email_verified=True, blood_group=blood_group)
    if request.user.is_authenticated:
        matching_donors = matching_donors.exclude(user=request.user)
    DonorRequestAlert.objects.bulk_create([
        DonorRequestAlert(donor=donor, blood_request=item) for donor in matching_donors
    ], ignore_conflicts=True)
    return JsonResponse({
        "id": item.id,
        "blood_group": item.blood_group,
        "hospital": item.hospital,
        "status": item.status,
        "notified_donors": matching_donors.filter(is_available=True).count(),
        "created_at": item.created_at.isoformat(),
    }, status=201)


@require_http_methods(["GET"])
def health(request):
    return JsonResponse({"status": "ok", "service": "BloodBridge"})


def register(request, role="donor"):
    is_receiver = role == "receiver"
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        age_text = request.POST.get("age", "").strip()
        phone = request.POST.get("phone", "").strip()
        blood_group = request.POST.get("blood_group", "").strip()
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        confirm = request.POST.get("confirm_password", "")
        errors = []
        age = None
        if not is_receiver:
            try:
                age = int(age_text)
                if not 1 <= age <= 120:
                    errors.append("Enter a valid age.")
            except ValueError:
                errors.append("Enter your age in years.")
        if blood_group not in {choice[0] for choice in BloodRequest.BLOOD_GROUPS}:
            errors.append("Choose a valid blood group.")
        if not name or len(name) > 150:
            errors.append("Enter your name (up to 150 characters).")
        if not re.fullmatch(r"[+0-9() .-]{7,24}", phone):
            errors.append("Enter a valid phone number.")
        try:
            validate_email(email)
            if len(email) > 254 or "." not in email.rsplit("@", 1)[-1]:
                raise ValidationError("Invalid email domain")
        except ValidationError:
            errors.append("Enter a valid email address, such as you@gmail.com or you@example.org.")
        if len(password) < 8 or not re.search(r"[A-Z]", password) or not re.search(r"[0-9]", password) or not re.search(r"[^A-Za-z0-9\s]", password):
            errors.append("Password needs at least 8 characters, one uppercase letter, one number, and one special character.")
        if password != confirm:
            errors.append("The passwords do not match.")
        User = get_user_model()
        if email and User.objects.filter(email__iexact=email).exists():
            errors.append("An account with that email already exists.")
        if phone and (DonorProfile.objects.filter(phone=phone).exists() or ReceiverProfile.objects.filter(phone=phone).exists()):
            errors.append("An account with that phone number already exists.")
        if not errors:
            try:
                with transaction.atomic():
                    user = User.objects.create_user(
                        username=f"{role}_{uuid.uuid4().hex}", email=email,
                        first_name=name, password=password,
                    )
                    if is_receiver:
                        profile = ReceiverProfile.objects.create(user=user, phone=phone, blood_group=blood_group)
                    else:
                        profile = DonorProfile.objects.create(user=user, age=age, phone=phone, blood_group=blood_group)
                request.session["verification_user_id"] = user.pk
                try:
                    send_code_for_session(request, profile)
                    if local_demo_codes():
                        messages.success(request, "Account created. Your demo code is shown below the verification field.")
                    else:
                        messages.success(request, "Account created. We sent a 6-digit verification code to your email.")
                except Exception:
                    messages.error(request, "Your account was created, but we could not send the code. Check SMTP settings, then request a new code.")
                return redirect("verify_email")
            except IntegrityError:
                errors.append("That email or phone number is already registered. Please sign in.")
        for error in errors:
            messages.error(request, error)
    return render(request, "auth.html", {"mode": "register", "role": role, "groups": DonorProfile.BLOOD_GROUPS, "values": request.POST if request.method == "POST" else {}})


def send_verification_code(profile):
    code = f"{secrets.randbelow(1_000_000):06d}"
    now = timezone.now()
    profile.verification_code_hash = make_password(code)
    profile.verification_code_expires_at = now + timedelta(minutes=10)
    profile.verification_attempts = 0
    profile.save(update_fields=["verification_code_hash", "verification_code_expires_at", "verification_attempts"])
    send_mail(
        "Your BloodBridge verification code",
        f"Your BloodBridge verification code is {code}. It expires in 10 minutes. If you did not create this account, ignore this email.",
        settings.DEFAULT_FROM_EMAIL,
        [profile.user.email],
        fail_silently=False,
    )
    profile.verification_last_sent_at = now
    profile.save(update_fields=["verification_last_sent_at"])
    return code


def local_demo_codes():
    return settings.DEBUG and settings.EMAIL_BACKEND.endswith("console.EmailBackend")


def send_code_for_session(request, profile):
    request.session.pop("demo_verification_code", None)
    code = send_verification_code(profile)
    if local_demo_codes() and request.session.get("verification_user_id") == profile.user_id:
        request.session["demo_verification_code"] = code


def verify_email(request):
    profile = None
    user_id = request.session.get("verification_user_id")
    if user_id:
        profile = profile_for_user_id(user_id)
    if request.method == "POST":
        if not profile:
            messages.error(request, "Start sign-up before entering a verification code.")
            return redirect("register")
        code = request.POST.get("code", "").strip()
        if profile.email_verified:
            messages.success(request, "Your email is already verified. Please sign in.")
            return redirect("login")
        if profile.verification_attempts >= 5:
            messages.error(request, "Too many incorrect attempts. Request a new code.")
        elif not profile.verification_code_expires_at or profile.verification_code_expires_at <= timezone.now():
            messages.error(request, "That code has expired. Request a new one.")
        elif not re.fullmatch(r"[0-9]{6}", code) or not profile.verification_code_hash or not check_password(code, profile.verification_code_hash):
            profile.verification_attempts += 1
            profile.save(update_fields=["verification_attempts"])
            messages.error(request, "That code is incorrect. Check the email and try again.")
        else:
            profile.email_verified = True
            profile.verification_code_hash = ""
            profile.verification_code_expires_at = None
            profile.save(update_fields=["email_verified", "verification_code_hash", "verification_code_expires_at"])
            request.session.pop("verification_user_id", None)
            request.session.pop("demo_verification_code", None)
            messages.success(request, "Email verified. You can now sign in.")
            return redirect("login")
    email = profile.user.email if profile else ""
    if email and "@" in email:
        local, domain = email.split("@", 1)
        email_hint = f"{local[:1]}{'•' * max(2, len(local) - 1)}@{domain}"
    else:
        email_hint = "your email"
    demo_code = None
    if local_demo_codes() and profile and not profile.email_verified and profile.verification_code_expires_at and profile.verification_code_expires_at > timezone.now():
        demo_code = request.session.get("demo_verification_code")
    return render(request, "verify.html", {"email_hint": email_hint, "email": email or "", "demo_code": demo_code})


def resend_verification_code(request):
    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        profile = (DonorProfile.objects.select_related("user").filter(user__email__iexact=email, email_verified=False).first()
                   or ReceiverProfile.objects.select_related("user").filter(user__email__iexact=email, email_verified=False).first())
        if local_demo_codes() and (not profile or request.session.get("verification_user_id") != profile.user_id):
            messages.info(request, "Use the browser session where you created the account to request a demo code.")
            return redirect("verify_email")
        if profile:
            cooldown = profile.verification_last_sent_at
            if cooldown and timezone.now() - cooldown < timedelta(seconds=60):
                messages.info(request, "Please wait a minute before requesting another code.")
                request.session["verification_user_id"] = profile.user_id
                return redirect("verify_email")
            try:
                request.session["verification_user_id"] = profile.user_id
                send_code_for_session(request, profile)
                if local_demo_codes():
                    messages.success(request, "Your new demo code is shown below the verification field.")
                else:
                    messages.success(request, "A new verification code has been emailed.")
            except Exception:
                messages.error(request, "We could not send the code. Check the SMTP settings and try again.")
        else:
            messages.info(request, "If that email belongs to an unverified account, a new code will be sent.")
    return redirect("verify_email")


def donor_login(request):
    if request.method == "GET" and request.GET.get("logged_out") == "1":
        messages.success(request, "You have been logged out.")
    if request.method == "POST":
        identifier = request.POST.get("identifier", "").strip()
        password = request.POST.get("password", "")
        User = get_user_model()
        if "@" in identifier:
            user = User.objects.filter(email__iexact=identifier).first()
        else:
            profile = (DonorProfile.objects.select_related("user").filter(phone=identifier).first()
                       or ReceiverProfile.objects.select_related("user").filter(phone=identifier).first())
            user = profile.user if profile else None
        if user and user.is_active and user.check_password(password):
            profile = account_profile(user)
            if not profile or not profile.email_verified:
                messages.error(request, "Verify your email before signing in.")
            else:
                login(request, user)
                messages.success(request, f"Welcome back, {user.first_name}.")
                return redirect("dashboard")
        else:
            messages.error(request, "Email or phone number and password did not match.")
    return render(request, "auth.html", {"mode": "login"})


def donor_logout(request):
    if request.method == "POST":
        logout(request)
        return redirect("/login/?logged_out=1")
    return redirect("home")


def add_review_details(donation, user):
    reviews = list(donation.reviews.all())
    donation.own_review = next((review for review in reviews if review.reviewer_id == user.pk), None)
    donation.received_review = next((review for review in reviews if review.reviewer_id != user.pk), None)




def requests_for_user(user):
    # Restore missing alerts for older requests and donors who registered later.
    active = list(BloodRequest.objects.filter(created_by=user, status__in=["open", "matched"]))
    groups = {item.blood_group for item in active}
    donors = list(DonorProfile.objects.filter(email_verified=True, blood_group__in=groups))
    DonorRequestAlert.objects.bulk_create([
        DonorRequestAlert(donor=donor, blood_request=item)
        for item in active for donor in donors
        if donor.blood_group == item.blood_group and donor.user_id != user.pk
    ], ignore_conflicts=True)
    options = DonorRequestAlert.objects.filter(
        Q(donor__email_verified=True, donor__blood_group=F("blood_request__blood_group"))
        & (Q(status="new", blood_request__status__in=["open", "matched"])
           | Q(status="responded") | Q(selected_at__isnull=False))
        | Q(donation__isnull=False)
    ).exclude(status="dismissed").select_related("donor__user", "donation", "receiver_star_review").prefetch_related("donation__reviews")
    own_requests = BloodRequest.objects.filter(created_by=user).prefetch_related(Prefetch(
        "donor_alerts",
        queryset=options,
        to_attr="offer_list",
    ))
    donor_ids = {offer.donor_id for item in own_requests for offer in item.offer_list}
    ratings = dict(DonationReview.objects.filter(donation__alert__donor_id__in=donor_ids)
                   .exclude(reviewer_id=F("donation__alert__donor__user_id"))
                   .values("donation__alert__donor_id").annotate(value=Avg("rating"))
                   .values_list("donation__alert__donor_id", "value"))
    history = {donor_id: [] for donor_id in donor_ids}
    for donor_id, donated_on in Donation.objects.filter(alert__donor_id__in=donor_ids).order_by("-donated_on").values_list("alert__donor_id", "donated_on"):
        history[donor_id].append(donated_on)
    for item in own_requests:
        item.selected_count = sum(bool(offer.selected_at) for offer in item.offer_list)
        item.confirmed_count = sum(bool(getattr(offer, "donation", None)) for offer in item.offer_list)
        item.offers = sum(offer.status == "responded" for offer in item.offer_list)
        for offer in item.offer_list:
            offer.donor_rating = ratings.get(offer.donor_id)
            offer.donor_history = history.get(offer.donor_id, [])
            donation = getattr(offer, "donation", None)
            if donation:
                add_review_details(donation, user)
    return own_requests


@login_required
def donor_dashboard(request):
    receiver = ReceiverProfile.objects.filter(user=request.user, email_verified=True).first()
    if receiver:
        own_requests = requests_for_user(request.user)
        donations = Donation.objects.filter(alert__blood_request__created_by=request.user)
        ratings = list(ReceiverStarReview.objects.filter(alert__blood_request__created_by=request.user).values_list("rating", flat=True))
        ratings.extend(DonationReview.objects.filter(
            donation__in=donations, donation__alert__receiver_star_review__isnull=True,
        ).exclude(reviewer=request.user).values_list("rating", flat=True))
        return render(request, "receiver_dashboard.html", {
            "profile": receiver, "own_requests": own_requests,
            "request_count": own_requests.count(),
            "open_count": own_requests.filter(status__in=["open", "matched"]).count(),
            "donation_count": donations.count(),
            "average_rating": sum(ratings) / len(ratings) if ratings else None,
        })
    profile = get_object_or_404(DonorProfile, user=request.user, email_verified=True)
    matching_requests = BloodRequest.objects.filter(
        blood_group=profile.blood_group, status__in=["open", "matched"],
        created_by__receiver_profile__email_verified=True,
    ).exclude(created_by=request.user)
    DonorRequestAlert.objects.bulk_create([
        DonorRequestAlert(donor=profile, blood_request=item) for item in matching_requests
    ], ignore_conflicts=True)
    alerts = DonorRequestAlert.objects.filter(
        donor=profile, blood_request__in=matching_requests,
    ).exclude(status="dismissed").select_related("blood_request").prefetch_related(Prefetch(
        "blood_request__donor_alerts",
        queryset=DonorRequestAlert.objects.filter(status="responded").select_related("donor__user"),
        to_attr="accepted_donors",
    )).order_by("-blood_request__is_emergency", "-created_at")
    donations = Donation.objects.filter(alert__donor=profile).select_related("alert__blood_request__created_by").prefetch_related("reviews")
    offers = DonorRequestAlert.objects.filter(donor=profile).filter(
        Q(status="responded") | Q(selected_at__isnull=False)
    ).select_related("blood_request", "donation", "receiver_star_review")
    history_offers = DonorRequestAlert.objects.filter(donor=profile).filter(
        Q(donor_reported_on__isnull=False) | Q(donation__isnull=False)
    ).select_related("blood_request__created_by", "donation").order_by("-donor_reported_on", "-created_at")
    active_tab = request.GET.get("tab", "requests")
    if active_tab not in ("availability", "requests", "tracking", "history"):
        active_tab = "requests"
    for donation in donations:
        add_review_details(donation, request.user)
    return render(request, "dashboard.html", {
        "profile": profile,
        "alerts": alerts,
        "offers": offers,
        "history_offers": history_offers, "active_tab": active_tab,
        "contact_count": alerts.count(),
        "responded_count": alerts.filter(status="responded").count(),
        "donations": donations, "donation_count": donations.count(),
        "average_rating": DonationReview.objects.filter(donation__in=donations).exclude(reviewer=request.user).aggregate(value=Avg("rating"))["value"],
        "my_request_count": BloodRequest.objects.filter(created_by=request.user).count(),
    })


@login_required
@require_http_methods(["POST"])
def respond_to_request(request, alert_id):
    profile = get_object_or_404(DonorProfile, user=request.user, email_verified=True)
    alert = get_object_or_404(DonorRequestAlert, pk=alert_id, donor=profile)
    with transaction.atomic():
        item = BloodRequest.objects.select_for_update().get(pk=alert.blood_request_id)
        alert = DonorRequestAlert.objects.select_for_update().get(pk=alert.pk)
        if item.status in ("open", "matched") and alert.status == "new":
            alert.status = "responded"
            alert.responded_at = timezone.now()
            alert.save(update_fields=["status", "responded_at"])
            messages.success(request, "Your acceptance was recorded. The requester can select you.")
    return redirect("/dashboard/?tab=requests")


@login_required
@require_http_methods(["POST"])
def decline_request(request, alert_id):
    profile = get_object_or_404(DonorProfile, user=request.user, email_verified=True)
    alert = get_object_or_404(DonorRequestAlert, pk=alert_id, donor=profile)
    with transaction.atomic():
        item = BloodRequest.objects.select_for_update().get(pk=alert.blood_request_id)
        alert = DonorRequestAlert.objects.select_for_update().get(pk=alert.pk)
        if item.status in ("open", "matched") and alert.status == "new" and not Donation.objects.filter(alert=alert).exists():
            alert.status = "dismissed"
            alert.selected_at = None
            alert.save(update_fields=["status", "selected_at"])
            update_request_status(item)
            messages.success(request, "Request declined.")
    return redirect("/dashboard/?tab=requests")


def update_request_status(item):
    if item.status in ("cancelled", "fulfilled"):
        return
    confirmed = Donation.objects.filter(alert__blood_request=item).count()
    selected = item.donor_alerts.filter(selected_at__isnull=False).count()
    item.status = "fulfilled" if confirmed >= item.bags_requested else "matched" if selected else "open"
    item.save(update_fields=["status"])


@login_required
@require_http_methods(["POST"])
def select_donor(request, alert_id):
    profile = account_profile(request.user)
    if not profile or not profile.email_verified:
        from django.http import Http404
        raise Http404
    alert = get_object_or_404(DonorRequestAlert, pk=alert_id, blood_request__created_by=request.user)
    with transaction.atomic():
        item = BloodRequest.objects.select_for_update().get(pk=alert.blood_request_id)
        alert = DonorRequestAlert.objects.select_for_update().select_related("donor").get(pk=alert.pk)
        if item.status not in ("open", "matched") or alert.status == "dismissed":
            messages.error(request, "This donor cannot be selected for this request.")
        elif alert.selected_at:
            messages.info(request, "This donor is already selected.")
        elif (not alert.donor.is_available and alert.status != "responded") or not alert.donor.email_verified or alert.donor.blood_group != item.blood_group:
            messages.error(request, "This donor is no longer available for this blood group.")
        elif item.donor_alerts.filter(selected_at__isnull=False).count() >= item.bags_requested:
            messages.error(request, "All requested bags already have a selected donor.")
        else:
            alert.selected_at = timezone.now()
            alert.save(update_fields=["selected_at"])
            update_request_status(item)
            messages.success(request, "Donor selected. They can accept from their dashboard.")
    return redirect("dashboard")


@login_required
@require_http_methods(["POST"])
def unselect_donor(request, alert_id):
    profile = account_profile(request.user)
    if not profile or not profile.email_verified:
        from django.http import Http404
        raise Http404
    alert = get_object_or_404(DonorRequestAlert, pk=alert_id, blood_request__created_by=request.user)
    with transaction.atomic():
        item = BloodRequest.objects.select_for_update().get(pk=alert.blood_request_id)
        alert = DonorRequestAlert.objects.select_for_update().get(pk=alert.pk)
        if item.status in ("open", "matched") and not Donation.objects.filter(alert=alert).exists():
            alert.selected_at = None
            alert.donor_reported_on = None
            alert.save(update_fields=["selected_at", "donor_reported_on"])
            update_request_status(item)
            messages.success(request, "Donor removed from the selection.")
    return redirect("dashboard")


@login_required
@require_http_methods(["POST"])
def report_donation(request, alert_id):
    donor = get_object_or_404(DonorProfile, user=request.user, email_verified=True)
    alert = get_object_or_404(DonorRequestAlert, pk=alert_id, donor=donor)
    try:
        donated_on = date.fromisoformat(request.POST.get("donated_on", ""))
        if donated_on > timezone.localdate():
            raise ValueError
    except ValueError:
        messages.error(request, "Enter a valid donation date that is not in the future.")
        return redirect("/dashboard/?tab=tracking")
    with transaction.atomic():
        item = BloodRequest.objects.select_for_update().get(pk=alert.blood_request_id)
        alert = DonorRequestAlert.objects.select_for_update().get(pk=alert.pk)
        if item.status in ("open", "matched") and alert.status == "responded" and not Donation.objects.filter(alert=alert).exists():
            alert.donor_reported_on = donated_on
            alert.save(update_fields=["donor_reported_on"])
            messages.success(request, "Donation reported. The requester can confirm receipt.")
        else:
            messages.error(request, "Only an accepted request can be marked as donated.")
    return redirect("/dashboard/?tab=tracking")


@login_required
@require_http_methods(["POST"])
def review_receiver(request, alert_id):
    donor = get_object_or_404(DonorProfile, user=request.user, email_verified=True)
    alert = get_object_or_404(DonorRequestAlert, pk=alert_id, donor=donor, status="responded",
                              blood_request__created_by__receiver_profile__email_verified=True)
    rating = request.POST.get("rating", "")
    if rating not in ("1", "2", "3", "4", "5"):
        messages.error(request, "Choose a rating from 1 to 5 stars.")
    else:
        ReceiverStarReview.objects.update_or_create(alert=alert, defaults={"rating": int(rating)})
        messages.success(request, "Your star review was saved.")
    return redirect("/dashboard/?tab=tracking")


@login_required
@require_http_methods(["POST"])
def set_availability(request):
    profile = get_object_or_404(DonorProfile, user=request.user, email_verified=True)
    value = request.POST.get("available")
    if value not in ("0", "1"):
        return redirect("dashboard")
    profile.is_available = value == "1"
    profile.save(update_fields=["is_available"])
    if profile.is_available:
        open_requests = BloodRequest.objects.filter(
            blood_group=profile.blood_group, status__in=["open", "matched"],
            created_by__receiver_profile__email_verified=True,
        ).exclude(created_by=request.user)
        DonorRequestAlert.objects.bulk_create([
            DonorRequestAlert(donor=profile, blood_request=item) for item in open_requests
        ], ignore_conflicts=True)
    messages.success(request, "Availability updated.")
    return redirect("/dashboard/?tab=availability")


@login_required
@require_http_methods(["GET"])
def emergency_alerts(request):
    profile = get_object_or_404(DonorProfile, user=request.user, email_verified=True)
    alerts = DonorRequestAlert.objects.filter(
        donor=profile, status="new", blood_request__status__in=["open", "matched"], blood_request__is_emergency=True,
        blood_request__created_by__receiver_profile__email_verified=True,
    ) if profile.is_available else DonorRequestAlert.objects.none()
    selected = DonorRequestAlert.objects.filter(
        donor=profile, selected_at__isnull=False, status="new", blood_request__status__in=["open", "matched"],
    )
    return JsonResponse({"count": alerts.count(), "selected_count": selected.count()})


@login_required
@require_http_methods(["GET"])
def tracking_updates(request):
    profile = account_profile(request.user)
    if not profile or not profile.email_verified:
        return JsonResponse({"error": "Profile unavailable."}, status=403)
    own = list(BloodRequest.objects.filter(created_by=request.user).order_by("id").values_list("id", "status", "bags_requested"))
    own_alerts = list(DonorRequestAlert.objects.filter(blood_request__created_by=request.user).order_by("id").values_list(
        "id", "status", "selected_at", "donor__is_available", "donor_reported_on", "donation__donated_on",
    ))
    rows = [own, own_alerts]
    if isinstance(profile, DonorProfile):
        offers = list(DonorRequestAlert.objects.filter(donor=profile).order_by("id").values_list(
            "id", "status", "selected_at", "donor_reported_on", "blood_request__status", "blood_request__is_emergency",
        ))
        accepted = list(DonorRequestAlert.objects.filter(
            blood_request__donor_alerts__donor=profile, status="responded",
        ).order_by("id").values_list("id", "status"))
        rows.extend([offers, accepted])
    revision = hashlib.sha256(json.dumps(rows, default=str).encode()).hexdigest()
    return JsonResponse({"revision": revision})


@login_required
@require_http_methods(["POST"])
def cancel_request(request, request_id):
    profile = account_profile(request.user)
    if not profile or not profile.email_verified:
        from django.http import Http404
        raise Http404
    with transaction.atomic():
        item = get_object_or_404(BloodRequest.objects.select_for_update(), pk=request_id, created_by=request.user)
        if item.status in ("open", "matched"):
            item.status = "cancelled"
            item.save(update_fields=["status"])
            messages.success(request, "Blood request cancelled.")
    return redirect("dashboard")


@login_required
@require_http_methods(["POST"])
def confirm_donation(request, alert_id):
    profile = account_profile(request.user)
    if not profile or not profile.email_verified:
        from django.http import Http404
        raise Http404
    try:
        donated_on = date.fromisoformat(request.POST.get("donated_on", ""))
        if donated_on > timezone.localdate():
            raise ValueError
    except ValueError:
        messages.error(request, "Enter a valid donation date that is not in the future.")
        return redirect("dashboard")
    alert = get_object_or_404(DonorRequestAlert, pk=alert_id, blood_request__created_by=request.user)
    with transaction.atomic():
        blood_request = BloodRequest.objects.select_for_update().get(pk=alert.blood_request_id)
        alert = DonorRequestAlert.objects.select_for_update().get(pk=alert.pk)
        if (blood_request.status not in ("open", "matched") or not alert.selected_at
                or alert.status != "responded" or Donation.objects.filter(alert=alert).exists()):
            messages.error(request, "Select an accepted donor before confirming a donation.")
        else:
            Donation.objects.create(alert=alert, donated_on=donated_on)
            update_request_status(blood_request)
            messages.success(request, "Donation recorded. Both accounts can now leave a review.")
    return redirect("dashboard")


@login_required
@require_http_methods(["POST"])
def review_donation(request, donation_id):
    donation = get_object_or_404(Donation.objects.select_related("alert__donor__user", "alert__blood_request"), pk=donation_id)
    if request.user.pk != donation.alert.blood_request.created_by_id or not account_profile(request.user) or not account_profile(request.user).email_verified:
        from django.http import Http404
        raise Http404
    rating = request.POST.get("rating", "")
    comment = request.POST.get("comment", "").strip()
    if rating not in ("1", "2", "3", "4", "5") or len(comment) > 500:
        messages.error(request, "Choose 1 to 5 stars and keep your comment under 500 characters.")
    else:
        DonationReview.objects.update_or_create(
            donation=donation, reviewer=request.user, defaults={"rating": int(rating), "comment": comment},
        )
        messages.success(request, "Your review has been saved.")
    return redirect("dashboard")
