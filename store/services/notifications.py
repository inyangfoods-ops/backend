import logging
import requests

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template import TemplateDoesNotExist
from django.template.loader import render_to_string
from django.utils.html import strip_tags


logger = logging.getLogger(__name__)


# =========================================================
# SMS SERVICE (TERMII)
# =========================================================

class SMSService:
    _configuration_warning_logged = False

    def __init__(self):

        self.api_key = getattr(settings, "TERMII_API_KEY", "").strip()
        self.sender_id = getattr(settings, "TERMII_SENDER_ID", "").strip()

        self.base_url = "https://api.ng.termii.com/api/sms/send"

        self._warn_if_misconfigured()

    def _warn_if_misconfigured(self):

        if SMSService._configuration_warning_logged:
            return

        missing = []

        if not self.api_key:
            missing.append("TERMII_API_KEY")

        if not self.sender_id:
            missing.append("TERMII_SENDER_ID")

        if missing:
            logger.warning(
                "Termii SMS is not fully configured. Missing %s.",
                ", ".join(missing),
            )

        SMSService._configuration_warning_logged = True

    def format_phone_number(self, phone):

        if not phone:
            return None

        phone = str(phone).strip().replace(" ", "")

        # Convert 08012345678 -> 2348012345678
        if phone.startswith("0"):
            phone = "234" + phone[1:]

        # Convert +2348012345678 -> 2348012345678
        if phone.startswith("+234"):
            phone = phone.replace("+", "")

        return phone

    def send(self, to_number: str, message: str):

        if not to_number or not message:
            return False

        if not self.api_key or not self.sender_id:
            logger.warning("Termii SMS settings missing.")
            return False

        formatted_phone = self.format_phone_number(to_number)

        payload = {
            "to": formatted_phone,
            "from": self.sender_id,
            "sms": message,
            "type": "plain",
            "channel": "generic",
            "api_key": self.api_key,
        }

        headers = {
            "Content-Type": "application/json"
        }

        try:

            response = requests.post(
                self.base_url,
                json=payload,
                headers=headers,
                timeout=30,
            )
            response.raise_for_status()

            response_data = response.json()

            logger.info(
                "SMS sent successfully to %s | Response: %s",
                formatted_phone,
                response_data,
            )

            return True

        except requests.exceptions.RequestException:
            logger.exception(
                "SMS delivery failed for %s",
                formatted_phone,
            )
            return False


# =========================================================
# EMAIL SERVICE
# =========================================================

class EmailService:

    def send(
        self,
        to_email: str,
        subject: str,
        template: str,
        context: dict,
    ):

        if not to_email or not subject or not template:
            return False

        template_base = (
            template
            if "/" in template
            else f"orders/emails/{template}"
        )

        try:

            # HTML TEMPLATE
            html_content = render_to_string(
                f"{template_base}.html",
                context,
            )

            # TXT TEMPLATE (fallback)
            try:
                text_content = render_to_string(
                    f"{template_base}.txt",
                    context,
                )
            except TemplateDoesNotExist:
                text_content = strip_tags(html_content)

            msg = EmailMultiAlternatives(
                subject=subject,
                body=text_content,
                from_email=getattr(
                    settings,
                    "DEFAULT_FROM_EMAIL",
                    "",
                ),
                to=[to_email],
            )

            msg.attach_alternative(
                html_content,
                "text/html",
            )

            msg.send()

            logger.info(
                "Email sent successfully to %s",
                to_email,
            )

            return True

        except TemplateDoesNotExist:

            logger.exception(
                "Email template %s could not be found",
                template_base,
            )

            return False

        except Exception:

            logger.exception(
                "Email delivery failed for %s",
                to_email,
            )

            return False


# =========================================================
# ORDER NOTIFICATION SERVICE
# =========================================================

class OrderNotificationService:

    def __init__(self):

        self.sms_service = SMSService()
        self.email_service = EmailService()

    def _get_customer_name(self, order):

        full_name = f"{order.first_name} {order.last_name}".strip()
        return full_name or order.email or "Customer"

    def send_customer_notifications(self, order):

        # =========================
        # SMS MESSAGE
        # =========================

        sms_message = (
            f"Hello {self._get_customer_name(order)}, "
            f"your Ettefoods order "
            f"#{order.id} has been received successfully. "
            f"We will begin processing shortly."
        )

        self.sms_service.send(
            to_number=order.phone,
            message=sms_message,
        )

        # =========================
        # EMAIL MESSAGE
        # =========================

        email_subject = f"Order #{order.id} Confirmation"

        email_context = {
            "order": order,
        }

        self.email_service.send(
            to_email=order.email,
            subject=email_subject,
            template="order_receipt",
            context=email_context,
        )

    def send_admin_notification(self, order):

        admin_phone = getattr(
            settings,
            "ORDER_ALERT_PHONE",
            "",
        )

        if not admin_phone:
            return

        admin_message = (
            f"New Order Received! "
            f"Order #{order.id} "
            f"from {self._get_customer_name(order)}."
        )

        self.sms_service.send(
            to_number=admin_phone,
            message=admin_message,
        )
