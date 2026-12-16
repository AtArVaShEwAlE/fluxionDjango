from django.urls import path

from . import consumers

websocket_urlpatterns = [
    path('ws/group/<int:group_id>/', consumers.GroupConsumer.as_asgi()),
    path('ws/user/', consumers.UserConsumer.as_asgi()),
]
