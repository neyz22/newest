from django.contrib import admin
from django.urls import path
from skillsync import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.dashboard, name='home'),
    path('register/', views.register, name='register'),
    path('login/', views.user_login, name='login'),
    path('logout/', views.user_logout, name='logout'),
    path('search-workers/', views.search_workers, name='search_workers'),
    path('make-payment/', views.make_payment, name='make_payment'),
    path('stk-push/', views.stk_push, name='stk_push'),
    path('mpesa-callback/', views.mpesa_callback, name='mpesa_callback'),
    path('terms/', views.terms, name='terms'),
    path('about/', views.about, name='about'),
    path('terms/', views.terms, name='terms'),
    path('contact/', views.contact, name='contact'),
    path('careers/', views.careers, name='careers'),
    path('privacy/', views.privacy, name='privacy'),
    path('user_dashboard/', views.user_dashboard, name='user_dashboard'),
    path('hirelink-care/', views.hirelink_care, name='hirelink_care'),
    path('report-dispute/', views.report_dispute, name='report_dispute'),
    path('delete-account/', views.delete_account, name='delete_account'),
]

