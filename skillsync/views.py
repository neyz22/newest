import base64
import json
import requests
from datetime import datetime

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt

from skillsync.forms import RegisterForm
from skillsync.models import User


# ─────────────────────────────────────────────
#  CORE AUTH & DASHBOARD VIEWS
# ─────────────────────────────────────────────

@login_required
def user_dashboard(request):
    """
    Renders the personalized user dashboard.
    This matches the 'user_dashboard' path in your urls.py.
    """
    profiles = User.objects.all().order_by('-date_joined')
    return render(request, 'user_dashboard.html', {
        'user': request.user,
        'profiles': profiles,
        'wallet_balance': getattr(request.user, 'wallet_balance', 0),
    })


def dashboard(request):
    if request.user.is_authenticated:
        return redirect('user_dashboard')  # Send them to the real dashboard

    profiles = User.objects.all().order_by('-date_joined')
    return render(request, 'home.html', {'profiles': profiles})

def register(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({'success': False, 'errors': {'detail': ['Invalid request.']}}, status=400)

        form = RegisterForm(data)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return JsonResponse({'success': True, 'message': f'Welcome, {user.full_name}!'})
        return JsonResponse({'success': False, 'errors': form.errors}, status=400)

    return redirect('user_dashboard')


def user_login(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({'success': False, 'errors': {'detail': ['Invalid request.']}}, status=400)

        user = authenticate(request, username=data.get('email', ''), password=data.get('password', ''))
        if user is not None:
            login(request, user)
            return JsonResponse({'success': True, 'message': f'Welcome back, {user.full_name}!'})
        return JsonResponse({'success': False, 'errors': {'detail': ['Invalid email or password.']}}, status=400)

    return redirect('user_dashboard')


def user_logout(request):
    logout(request)
    return redirect('home')


# ─────────────────────────────────────────────
#  WORKER SEARCH & PAYMENTS
# ─────────────────────────────────────────────

def search_workers(request):
    query = request.GET.get('q', '').strip()
    users = User.objects.filter(
        Q(full_name__icontains=query) | Q(skills__icontains=query) | Q(role__icontains=query)
    ) if query else []

    return JsonResponse({
        'workers': [
            {
                'id': u.id,
                'full_name': u.full_name,
                'role': u.role,
                'skills': u.skills,
                'hourly_wage': str(u.hourly_wage) if u.hourly_wage else 'N/A',
            } for u in users
        ]
    })


# ─────────────────────────────────────────────
#  M-PESA INTEGRATION (STK PUSH & WITHDRAW)
# ─────────────────────────────────────────────

def get_mpesa_token():
    credentials = base64.b64encode(f"{settings.MPESA_CONSUMER_KEY}:{settings.MPESA_CONSUMER_SECRET}".encode()).decode()
    response = requests.get(
        'https://sandbox.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials',
        headers={'Authorization': f'Basic {credentials}'}
    )
    return response.json().get('access_token')


def get_stk_password():
    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    raw = f"{settings.MPESA_SHORTCODE}{settings.MPESA_PASSKEY}{timestamp}"
    return base64.b64encode(raw.encode()).decode(), timestamp


@login_required
def stk_push(request):
    """CLIENT SIDE: Initiates an STK Push to pay a worker."""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            phone = data.get('phone', '').strip().replace('+', '')
            if phone.startswith('0'): phone = '254' + phone[1:]

            token = get_mpesa_token()
            password, timestamp = get_stk_password()

            payload = {
                'BusinessShortCode': settings.MPESA_SHORTCODE,
                'Password': password, 'Timestamp': timestamp,
                'TransactionType': 'CustomerPayBillOnline',
                'Amount': int(data.get('amount')),
                'PartyA': phone, 'PartyB': settings.MPESA_SHORTCODE,
                'PhoneNumber': phone,
                'CallBackURL': settings.MPESA_CALLBACK_URL,
                'AccountReference': f'HL-{data.get("worker_id", "pay")}',
                'TransactionDesc': 'HireLink Payment'
            }

            res = requests.post(
                'https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest',
                json=payload, headers={'Authorization': f'Bearer {token}'}
            )
            return JsonResponse(res.json())
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)}, status=500)
    return JsonResponse({'success': False, 'error': 'Method not allowed'}, status=405)


@login_required
def withdraw_funds(request):
    """WORKER SIDE: Cash out wallet balance to M-Pesa via B2C."""
    if request.method == 'POST':
        user = request.user
        amount = getattr(user, 'wallet_balance', 0)

        if amount < 10:
            messages.error(request, "Insufficient balance (Min KES 10).")
            return redirect('user_dashboard')

        token = get_mpesa_token()
        payload = {
            "InitiatorName": settings.MPESA_INITIATOR_NAME,
            "SecurityCredential": settings.MPESA_SECURITY_CREDENTIAL,
            "CommandID": "BusinessPayment",
            "Amount": int(amount),
            "PartyA": settings.MPESA_SHORTCODE,
            "PartyB": user.phone_number,
            "Remarks": "HireLink Withdrawal",
            "QueueTimeOutURL": settings.MPESA_CALLBACK_URL,
            "ResultURL": settings.MPESA_CALLBACK_URL,
        }

        requests.post('https://sandbox.safaricom.co.ke/mpesa/b2c/v1/paymentrequest',
                      json=payload, headers={'Authorization': f'Bearer {token}'})

        user.wallet_balance = 0
        user.save()
        messages.success(request, "Withdrawal initiated! Check your phone.")

    return redirect('user_dashboard')


@csrf_exempt
def mpesa_callback(request):
    """Handles Safaricom confirmation."""
    if request.method == 'POST':
        data = json.loads(request.body)
        print(f"M-Pesa Callback: {json.dumps(data, indent=2)}")
    return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})


@login_required
def make_payment(request):
    """
    Renders the payment page.
    Expects a 'worker_id' in the URL (e.g., /make-payment/?worker_id=1)
    """
    worker_id = request.GET.get('worker_id')
    worker = None
    if worker_id:
        try:
            worker = User.objects.get(id=worker_id)
        except User.DoesNotExist:
            messages.error(request, "Worker not found.")
            return redirect('user_dashboard')

    return render(request, 'make_payment.html', {'worker': worker})
# ─────────────────────────────────────────────
#  STATIC PAGES
# ─────────────────────────────────────────────

def about(request): return render(request, 'about.html')
def terms(request): return render(request, 'terms.html')
def contact(request): return render(request, 'contact.html')
def careers(request): return render(request, 'careers.html')
def privacy(request): return render(request, 'privacy.html')

def report_dispute(request):
    return render(request, 'report_dispute.html', {'user': request.user})

def hirelink_care(request):
    return render(request, 'hirelink_care.html', {'user': request.user})

from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.contrib.auth.decorators import login_required

@login_required
def delete_account(request):
    if request.method == "POST":
        user = request.user
        logout(request) # Log them out first
        user.delete()   # Delete user from DB
        messages.success(request, "Your account has been successfully deleted.")
        return redirect('home') # Redirect to landing page
    return redirect('home')