import os
from rest_framework import serializers
from .models import Members, MemberLink, Links, SdwanPackage, BaaStatus, LinkRole, LinkProvider
from .rbac import writable_fields, readable_fields, CORE_EDIT_FIELDS
from .changelog import audit, snapshot

# C83/V86: one tuple owns the link audit fields; `_link_snapshot` in apis.py
# imports this so create, update and delete log the same set.
LINK_LOG_FIELDS = ("role", "service", "provider", "capacity", "sid", "activated_at")

class MemberLinkSerializer(serializers.ModelSerializer):
    member = serializers.PrimaryKeyRelatedField(
        queryset=Members.objects.all(), write_only=True, required=False
    )
    role = serializers.SlugRelatedField(
        slug_field="name", queryset=LinkRole.objects.all(), required=False, allow_null=True
    )
    service = serializers.PrimaryKeyRelatedField(
        queryset=Links.objects.all(), required=False, allow_null=True
    )
    provider = serializers.SlugRelatedField(
        slug_field="name", queryset=LinkProvider.objects.all(), required=True, allow_null=True
    )

    def validate(self, attrs):
        # C63/V67: a NEW link must carry a provider. An EXISTING one may clear
        # it to NULL — the export writes a blank cell for a legacy link (C74),
        # and the lookup rows are never fabricated.
        if self.instance is None and attrs.get("provider") is None:
            raise serializers.ValidationError({"provider": "Bidang ini wajib diisi."})
        return attrs

    _LOG_FIELDS = LINK_LOG_FIELDS

    def create(self, validated_data):
        # C83/V85: absent -> today; explicit null stays NULL.
        if "activated_at" not in validated_data:
            from django.utils import timezone
            validated_data["activated_at"] = timezone.localdate()
        obj = super().create(validated_data)
        audit(obj, self.context, "create", {f: None for f in self._LOG_FIELDS})
        return obj

    def update(self, instance, validated_data):
        before = snapshot(instance, self._LOG_FIELDS)
        obj = super().update(instance, validated_data)
        audit(obj, self.context, "update", before)
        return obj

    class Meta:
        model = MemberLink
        fields = ("id", "member", "role", "service", "provider", "capacity", "sid", "activated_at")


class MemberSerializer(serializers.ModelSerializer):
    member_links = MemberLinkSerializer(many=True, read_only=True)
    network_name = serializers.CharField(source="network.name", read_only=True)
    network_group = serializers.SerializerMethodField()
    is_online = serializers.SerializerMethodField()
    links = serializers.PrimaryKeyRelatedField(many=True, read_only=True)

    sdwan_package = serializers.SlugRelatedField(
        slug_field="name",
        queryset=SdwanPackage.objects.all(),
        required=False,
        allow_null=True,
    )
    baa_status_category = serializers.SlugRelatedField(
        slug_field="name",
        queryset=BaaStatus.objects.all(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = Members
        fields = (
            "id",
            "name",
            "member_code",
            "member_id",
            "address",
            "location",
            "online_at",
            "offline_at",
            "network",
            "network_name",
            "network_group",
            "links",
            "member_links",
            "service_line",
            "quota_string",
            "upload_baa",
            "invoice_number",
            "invoice_file",
            "invoice_attachment",
            "po_file_user",
            "po_file_vendor",
            "bap_file",
            "ip_address",
            "sdwan_package",
            "project_number",
            "baa_status_category",
            "notes",
            "is_manual",
            "is_online",
        )
        read_only_fields = ("is_manual",)

    def get_network_group(self, obj):
        return obj.network_group()

    def get_is_online(self, obj):
        if obj.offline_at is None:
            return 1
        from django.utils import timezone
        return 1 if obj.offline_at >= timezone.now() else 0

    _FILE_FIELDS = (
        "upload_baa",
        "invoice_file",
        "invoice_attachment",
        "po_file_user",
        "po_file_vendor",
        "bap_file",
    )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        for f in self._FILE_FIELDS:
            val = data.get(f)
            if val and isinstance(val, str) and val.startswith("http"):
                data[f] = val.split("/media/", 1)[-1]
        return data

    def _assert_writable(self, validated_data):
        user = self.context.get("request").user if self.context.get("request") else None
        if user is None:
            return
        allowed = writable_fields(user)
        denied = [f for f in validated_data if f not in allowed]
        if denied:
            raise serializers.ValidationError(
                {"detail": "Role lacks write permission for field(s): %s" % ", ".join(denied)}
            )

    def update(self, instance, validated_data):
        self._assert_writable(validated_data)
        if not instance.is_manual:
            denied_core = [f for f in validated_data if f in CORE_EDIT_FIELDS]
            if denied_core:
                raise serializers.ValidationError(
                    {"detail": "Synced (upstream) sites: core fields read-only — %s" % ", ".join(denied_core)}
                )
        # C79/V81: snapshot BEFORE the write, log the fields that really changed.
        before = snapshot(instance, validated_data.keys())
        obj = super().update(instance, validated_data)
        audit(obj, self.context, "update", before)
        return obj

    def create(self, validated_data):
        self._assert_writable(validated_data)
        obj = super().create(validated_data)
        audit(obj, self.context, "create", {f: None for f in validated_data})
        return obj


ALLOWED_UPLOAD_EXT = (".pdf", ".xls", ".xlsx", ".doc", ".docx")
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10 MB


class MemberFileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Members
        fields = (
            "upload_baa",
            "po_file_user",
            "po_file_vendor",
            "invoice_file",
            "invoice_attachment",
            "bap_file",
        )
        extra_kwargs = {
            "upload_baa": {"required": False},
            "po_file_user": {"required": False},
            "po_file_vendor": {"required": False},
            "invoice_file": {"required": False},
            "invoice_attachment": {"required": False},
            "bap_file": {"required": False},
        }

    def validate(self, attrs):
        for name, file_obj in attrs.items():
            ext = os.path.splitext(file_obj.name)[1].lower()
            if ext not in ALLOWED_UPLOAD_EXT:
                raise serializers.ValidationError(
                    {"detail": "%s: unsupported file type '%s'" % (name, ext)}
                )
            if file_obj.size > MAX_UPLOAD_SIZE:
                raise serializers.ValidationError(
                    {"detail": "%s: file exceeds %d MB limit" % (name, MAX_UPLOAD_SIZE // (1024 * 1024))}
                )
        return attrs

    def _assert_writable(self, validated_data):
        user = self.context.get("request").user if self.context.get("request") else None
        if user is not None:
            allowed = writable_fields(user)
            denied = [f for f in validated_data if f not in allowed]
            if denied:
                raise serializers.ValidationError(
                    {"detail": "Role lacks write permission for field(s): %s" % ", ".join(denied)}
                )

    def update(self, instance, validated_data):
        self._assert_writable(validated_data)
        before = snapshot(instance, validated_data.keys())
        obj = super().update(instance, validated_data)
        audit(obj, self.context, "update", before)
        return obj
