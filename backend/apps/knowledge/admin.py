from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from pypdf.errors import PdfReadError

from .index import ingest
from .models import Source


class ImportForm(forms.Form):
    title = forms.CharField(max_length=180, label="Название",
                            help_text="Повторное использование названия заменит документ.")
    url = forms.CharField(max_length=1000, required=False, label="Ссылка на PDF",
                          validators=[URLValidator(schemes=["https", "http"])])
    pdf = forms.FileField(label="Публичный PDF")

    def clean_pdf(self):
        file = self.cleaned_data["pdf"]
        if file.size > 20 * 1024 * 1024 or file.read(5) != b"%PDF-":
            raise ValidationError("Выберите PDF размером до 20 МБ.")
        file.seek(0)
        return file


@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    list_display = ("title", "encoder", "managed", "checked", "updated")
    readonly_fields = ("title", "url", "encoder", "digest", "updated", "managed", "checked")
    change_list_template = "knowledge/list.html"

    def has_add_permission(self, request):
        return False

    def get_urls(self):
        return [path("import-pdf/", self.admin_site.admin_view(self.upload),
                     name="knowledge_import")] + super().get_urls()

    def upload(self, request):
        if not request.user.is_superuser:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        form = ImportForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            try:
                count, skipped = ingest(data["pdf"].file, data["title"], data["url"])
            except (PdfReadError, ValueError, ImportError, OSError) as exc:
                form.add_error(None, str(exc))
            else:
                self.message_user(request, f"Фрагментов в индексе: {count}")
                if skipped:
                    self.message_user(request, f"Страницы без текста: {skipped}", messages.WARNING)
                return HttpResponseRedirect(reverse("admin:knowledge_source_changelist"))
        return TemplateResponse(request, "knowledge/import.html", {
            **self.admin_site.each_context(request), "title": "Добавить публичный PDF", "form": form,
        })
