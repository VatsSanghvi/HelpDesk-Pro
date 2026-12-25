from . import views
from django.urls import path
from django.contrib.auth import views as auth_views
from django.contrib.auth.urls import urlpatterns as auth_url_patterns
from .throttle import ThrottledLoginView, ThrottledPasswordResetView

urlpatterns = [
    path('', views.home, name='home'),
    path('login/', ThrottledLoginView.as_view(redirect_authenticated_user=True), name='login'),
    # Listed before Django's own auth URLs below, so this one is used.
    path('password_reset/', ThrottledPasswordResetView.as_view(), name='password_reset'),
    path('logout/', auth_views.LogoutView.as_view(next_page='login'), name='logout'),

    # USER URLS
    path('user_list/', views.UserListView.as_view(), name='user_list'),
    path('user_list_role/<str:role>', views.UserListView.as_view(), name='user_list_role'),
    path('user_detail/<int:pk>', views.UserDetailView.as_view(), name='user_detail'),
    path('user_create/', views.UserCreateView.as_view(), name='user_create'),
    path('user_update/<int:pk>', views.UserUpdateView.as_view(), name='user_update'),
    
    path('profile/<int:pk>', views.UserDetailView.as_view(), name='profile'),
    path('profile_update/<int:pk>', views.UserUpdateView.as_view(), name='profile_update'),
]

urlpatterns += auth_url_patterns[1:]
