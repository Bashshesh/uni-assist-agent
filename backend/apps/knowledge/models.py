from django.db import models


class Source(models.Model):
    title = models.CharField(max_length=180, unique=True)
    url = models.URLField(max_length=1000, blank=True)
    digest = models.CharField(max_length=64)
    encoder = models.CharField(max_length=120)
    managed = models.BooleanField(default=False)
    checked = models.DateTimeField(null=True, blank=True)
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title


class Chunk(models.Model):
    source = models.ForeignKey(Source, on_delete=models.CASCADE, related_name="chunks")
    page = models.PositiveIntegerField()
    text = models.TextField()
    embedding = models.JSONField(null=True)
