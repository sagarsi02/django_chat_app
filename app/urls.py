from app import views
from django.urls import path

# Create your views here.

urlpatterns = [
    path('', view=views.welcome_api_view, name='home'),
    path('chat-app/', view=views.chat_api_view, name='chat'),
    path('auth/login/', view=views.login_view, name='login'),
    path('auth/logout/', view=views.logout_view, name='logout'),
    path('auth/signup/', view=views.signup_view, name='signup'),
    path('pdf-chat-app/', view=views.pdf_chat_api_view, name='pdf_chat'),
    path('chat-app/poll-answer/', view=views.poll_chat_answer_view, name='chat_poll_answer'),
    path('chat-app/mark-timeout/', view=views.mark_chat_timeout_view, name='chat_mark_timeout'),
    path('chat-app/send-message/', view=views.send_chat_message_view, name='chat_send_message'),
]
