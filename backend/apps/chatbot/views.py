import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import ChatRequestSerializer, ChatResponseSerializer
from .services import get_chat_response

logger = logging.getLogger(__name__)


class ChatView(APIView):
    def post(self, request):
        serializer = ChatRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            result = get_chat_response(data["message"], data["history"])
            return Response(ChatResponseSerializer(result).data)
        except Exception as exc:
            logger.error("Chat unavailable: %s", type(exc).__name__)
            return Response(
                {"error": "Поиск или генерация ответа временно недоступны."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
