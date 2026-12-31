from unittest.mock import patch, MagicMock
from django.test import TestCase, override_settings
from django.utils import timezone
from django.conf import settings
from datetime import timedelta
from networks.models import Networks
from .models import Members, MemberLink, SdwanPackage
from accounts.models import User, Organizations
from .views import prepare_data, randomize_coordinate, get_members_by_user


class QuotaParsingTest(TestCase):
    """T1: Tests for Members quota parsing methods. Cites V6."""

    def setUp(self):
        self.network = Networks.objects.create(
            name="Test Network", network_id="NET001"
        )

    def _make(self, quota_string):
        return Members.objects.create(
            name="Test Site",
            member_id="M001",
            network=self.network,
            quota_string=quota_string,
        )

    # --- get_quota_type ---

    def test_quota_type_returns_fourth_field(self):
        m = self._make("10GB/50GB/30/dpi")
        self.assertEqual(m.get_quota_type(), "dpi")

    def test_quota_type_empty_string(self):
        m = self._make("")
        self.assertEqual(m.get_quota_type(), "")

    def test_quota_type_none(self):
        m = self._make(None)
        self.assertEqual(m.get_quota_type(), "")

    def test_quota_type_too_few_fields(self):
        m = self._make("10GB/50GB")
        self.assertEqual(m.get_quota_type(), "")

    # --- get_quota_current ---

    def test_quota_current_returns_first_field(self):
        m = self._make("10GB/50GB/30/dpi")
        self.assertEqual(m.get_quota_current(), "10GB")

    def test_quota_current_empty(self):
        m = self._make("")
        self.assertEqual(m.get_quota_current(), "")

    # --- get_quota_usage ---

    def test_quota_usage_calculates_difference(self):
        m = self._make("10GB/50GB/30/dpi")
        self.assertEqual(m.get_quota_usage(), "40.0GB")

    def test_quota_usage_empty_string_returns_zero(self):
        m = self._make("")
        self.assertEqual(m.get_quota_usage(), "0GB")

    def test_quota_usage_none_returns_zero(self):
        m = self._make(None)
        self.assertEqual(m.get_quota_usage(), "0GB")

    def test_quota_usage_missing_total(self):
        m = self._make("10GB")
        self.assertEqual(m.get_quota_usage(), "0GB")

    # --- get_quota_day ---

    def test_quota_day_returns_third_field(self):
        m = self._make("10GB/50GB/30/dpi")
        self.assertEqual(m.get_quota_day(), "30")

    def test_quota_day_empty(self):
        m = self._make("")
        self.assertEqual(m.get_quota_day(), "")

    # --- get_quota_string_no_total ---

    def test_quota_string_no_total(self):
        m = self._make("10GB/50GB/30/dpi")
        self.assertEqual(m.get_quota_string_no_total(), "10GB/30/DPI")

    def test_quota_string_no_total_empty(self):
        m = self._make("")
        self.assertEqual(m.get_quota_string_no_total(), "")


class PrepareDataTest(TestCase):
    """T2: Tests for prepare_data WKT parsing. Cites V14, V18."""

    def setUp(self):
        self.network = Networks.objects.create(name="N", network_id="N1")

    def _member(self, location=None):
        return Members.objects.create(
            name="S", member_id="M1", network=self.network, location=location
        )

    def test_valid_wkt_parsed_correctly(self):
        """WKT in ';POINT(lng lat)' format (after semicolon split)."""
        m = self._member(location=";POINT(106.8 -6.2)")
        result = prepare_data(Members.objects.filter(pk=m.pk))
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['lng'], '106.8')
        self.assertEqual(result[0]['lat'], '-6.2')

    def test_none_location_falls_back(self):
        m = self._member(location=None)
        result = prepare_data(Members.objects.filter(pk=m.pk))
        self.assertEqual(len(result), 1)
        self.assertIn('lat', result[0])
        self.assertIn('lng', result[0])

    def test_malformed_wkt_no_semicolon_falls_back(self):
        m = self._member(location="garbage")
        result = prepare_data(Members.objects.filter(pk=m.pk))
        self.assertEqual(len(result), 1)
        # Falls back to default location (with random offset)
        self.assertIn('lat', result[0])
        self.assertIn('lng', result[0])

    def test_empty_location_string_falls_back(self):
        m = self._member(location="")
        result = prepare_data(Members.objects.filter(pk=m.pk))
        self.assertEqual(len(result), 1)
        self.assertIn('lat', result[0])

    def test_empty_queryset(self):
        result = prepare_data(Members.objects.none())
        self.assertEqual(result, [])

    def test_randomize_coordinate_shifts_duplicates(self):
        members = [
            {'lat': '-6.2', 'lng': '106.8', 'id': 1, 'name': 'A'},
            {'lat': '-6.2', 'lng': '106.8', 'id': 2, 'name': 'B'},
        ]
        result = randomize_coordinate(members)
        self.assertEqual(len(result), 2)

    def test_member_fields_populated(self):
        m = self._member(location=";POINT(106.8 -6.2)")
        result = prepare_data(Members.objects.filter(pk=m.pk))
        self.assertEqual(result[0]['name'], 'S')
        self.assertEqual(result[0]['member_id'], 'M1')
        self.assertEqual(result[0]['id'], m.pk)


class OnlineStatusTest(TestCase):
    """T6: Tests for online/offline status. Cites V5."""

    def setUp(self):
        self.network = Networks.objects.create(name="N", network_id="N1")

    def _member(self, offline_at=None):
        return Members.objects.create(
            name="S", member_id="M1", network=self.network,
            offline_at=offline_at
        )

    def test_none_offline_at_is_online(self):
        m = self._member(offline_at=None)
        result = prepare_data(Members.objects.filter(pk=m.pk))
        self.assertEqual(result[0]['is_online'], 1)

    def test_future_offline_at_is_online(self):
        future = timezone.now() + timedelta(hours=1)
        m = self._member(offline_at=future)
        result = prepare_data(Members.objects.filter(pk=m.pk))
        self.assertEqual(result[0]['is_online'], 1)

    def test_past_offline_at_is_offline(self):
        past = timezone.now() - timedelta(hours=1)
        m = self._member(offline_at=past)
        result = prepare_data(Members.objects.filter(pk=m.pk))
        self.assertEqual(result[0]['is_online'], 0)


@override_settings(AUTHENTICATION_BACKENDS=['django.contrib.auth.backends.ModelBackend'])
class OrgFilteringTest(TestCase):
    """T3: Tests for get_members_by_user org filtering. Cites V7, V15."""

    def setUp(self):
        self.network = Networks.objects.create(name="N", network_id="N1")
        self.org = Organizations.objects.create(name="Org1")
        self.org.networks.add(self.network)
        self.user = User.objects.create_user(
            username="testuser", password="pass1234",
            organization=self.org
        )
        self.superuser = User.objects.create_superuser(
            username="admin", password="pass1234"
        )
        self.member = Members.objects.create(
            name="S", member_id="M1", network=self.network
        )
        self.client.login(username="testuser", password="pass1234")

    def test_org_user_sees_org_members(self):
        response = self.client.get(
            f'/api/members/get_by_user/{self.user.id}/'
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['member_id'], 'M1')

    def test_unauthenticated_returns_302(self):
        self.client.logout()
        response = self.client.get(
            f'/api/members/get_by_user/{self.user.id}/'
        )
        self.assertEqual(response.status_code, 302)

    def test_superuser_sees_all(self):
        self.client.login(username="admin", password="pass1234")
        response = self.client.get(
            f'/api/members/get_by_user/{self.superuser.id}/'
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)


@override_settings(AUTHENTICATION_BACKENDS=['django.contrib.auth.backends.ModelBackend'])
class ExternalOrgScopeTest(TestCase):
    """Regression: `External Network`/`External` must be org-scoped, not all-rows.
    They were previously in the all-rows predicate, leaking every org's sites and
    networks. Cites SPEC §I RBAC map."""

    def setUp(self):
        from django.contrib.auth.models import Group
        from rest_framework.test import APIClient

        g = Group.objects.get_or_create(name="External Network")[0]

        self.net_a = Networks.objects.create(name="NetA", network_id="NA")
        self.net_b = Networks.objects.create(name="NetB", network_id="NB")
        self.org_a = Organizations.objects.create(name="OrgA")
        self.org_a.networks.add(self.net_a)
        self.org_b = Organizations.objects.create(name="OrgB")
        self.org_b.networks.add(self.net_b)

        self.mine = Members.objects.create(
            name="Mine", member_id="MA", network=self.net_a
        )
        self.theirs = Members.objects.create(
            name="Theirs", member_id="MB", network=self.net_b
        )

        self.user = User.objects.create_user(
            username="ext", password="pass1234", organization=self.org_a
        )
        self.user.groups.add(g)
        self.other = User.objects.create_user(
            username="other", password="pass1234", organization=self.org_b
        )

        from django.test import Client

        self.api = APIClient()
        self.api.force_authenticate(self.user)
        self.sess = Client()
        self.sess.force_login(self.user)

    def test_predicate_denies_external_network(self):
        from .rbac import sees_all_sites
        self.assertFalse(sees_all_sites(self.user))

    def test_sites_list_org_scoped(self):
        r = self.api.get("/api/members/sites/")
        self.assertEqual(r.status_code, 200)
        ids = {row["member_id"] for row in r.json()["results"]}
        self.assertEqual(ids, {"MA"})

    def test_networks_list_org_scoped(self):
        r = self.api.get("/api/networks/")
        self.assertEqual(r.status_code, 200)
        names = {row["name"] for row in r.json()["results"]}
        self.assertEqual(names, {"NetA"})

    def test_legacy_feed_ignores_url_user_id(self):
        # Was an IDOR: passing other's id returned other's sites.
        r = self.sess.get(f"/api/members/get_by_user/{self.other.id}/")
        self.assertEqual(r.status_code, 200)
        ids = {row["member_id"] for row in r.json()}
        self.assertEqual(ids, {"MA"})

    def test_group_member_sites_detail_org_scoped(self):
        # Groups are a global taxonomy, but member_sites_detail leaked every
        # org's site NAMES to any authed reader.
        from networks.models import NetworksGroup
        g = NetworksGroup.objects.create(name="G")
        g.member_sites.add(self.mine, self.theirs)
        r = self.api.get("/api/networks/groups/")
        self.assertEqual(r.status_code, 200)
        rows = r.json()["results"] if isinstance(r.json(), dict) else r.json()
        gid = next(row for row in rows if row["id"] == g.id)
        names = {m["name"] for m in gid["member_sites_detail"]}
        self.assertEqual(names, {"Mine"})
        self.assertEqual(gid["sites"], 1)


class LookupApiTest(TestCase):
    """T38/T41: superuser-only lookup CRUD. Cites V37,V38,V39,V43,V44."""

    def setUp(self):
        from rest_framework.test import APIClient
        from .models import SdwanPackage, BaaStatus, LinkRole

        self.client = APIClient()
        self.superuser = User.objects.create_superuser(
            username="admin", password="pass1234"
        )
        self.staff = User.objects.create_user(
            username="staff", password="pass1234", is_staff=True
        )
        self.plain = User.objects.create_user(
            username="plain", password="pass1234"
        )
        # name-unique (V38); migration 0012 seeds rows via get_or_create,
        # so use get_or_create here to avoid UNIQUE collision ("Lite"/"New Link"/"MAIN").
        self.sdwan, _ = SdwanPackage.objects.get_or_create(name="Lite")
        self.baa, _ = BaaStatus.objects.get_or_create(name="New Link")
        self.role, _ = LinkRole.objects.get_or_create(name="MAIN")


    @staticmethod
    def _url(kind, pk=None):
        base = f"/api/members/lookups/{kind}/"
        return base if pk is None else f"{base}{pk}/"

    def test_superuser_can_list_all_kinds(self):
        self.client.force_authenticate(user=self.superuser)
        for kind in ("sdwan", "baa", "role"):
            r = self.client.get(self._url(kind))
            self.assertEqual(r.status_code, 200)
            # DRF PageNumberPagination default → {count, results:[...]}
            row = r.data["results"][0]
            self.assertIn("id", row)
            self.assertIn("name", row)
    def test_superuser_can_create_and_rename(self):
        self.client.force_authenticate(user=self.superuser)
        r = self.client.post(self._url("sdwan"), {"name": "Pro"}, format="json")
        self.assertEqual(r.status_code, 201)
        pk = r.data["id"]
        r = self.client.patch(self._url("sdwan", pk), {"name": "Pro Max"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["name"], "Pro Max")

    def test_non_superuser_denied(self):
        # staff-not-superuser must NOT pass (V43: IsAdminUser would leak)
        for user in (self.staff, self.plain):
            self.client.force_authenticate(user=user)
            r = self.client.get(self._url("sdwan"))
            self.assertEqual(r.status_code, 403)

    def test_unaauthenticated_denied(self):
        r = self.client.get(self._url("sdwan"))
        self.assertEqual(r.status_code, 401)

    def test_duplicate_name_rejected(self):
        self.client.force_authenticate(user=self.superuser)
        r = self.client.post(self._url("sdwan"), {"name": "Lite"}, format="json")
        self.assertEqual(r.status_code, 400)  # V38 unique

    def test_no_delete_route(self):
        self.client.force_authenticate(user=self.superuser)
        r = self.client.delete(self._url("sdwan", self.sdwan.pk))
        self.assertIn(r.status_code, (404, 405))  # V39/V44 no destroy


class MemberCodeSalesRbacTest(TestCase):
    """T42/T43: member_code (Kode Situs) is Sales-writable on synced, denied for other roles. Cites V5,V20."""

    def setUp(self):
        from django.contrib.auth.models import Group
        from rest_framework.test import APIClient

        self.client = APIClient()
        org = Organizations.objects.create(name="Org")
        net = Networks.objects.create(name="Net", network_id="NET1")
        org.networks.add(net)
        self.sales = User.objects.create_user(username="sales1", password="pass1234", organization=org)
        self.sales.groups.add(Group.objects.get_or_create(name="Sales")[0])
        self.finance = User.objects.create_user(username="fin1", password="pass1234", organization=org)
        self.finance.groups.add(Group.objects.get_or_create(name="Finance")[0])
        self.site = Members.objects.create(name="Synced Site", member_id="S1", is_manual=False, network=net)

    def test_sales_can_write_member_code_on_synced(self):
        # V5/V20: member_code is a feature field (in WRITE_BY_ROLE["Sales"]),
        # so the is_manual=False core gate must NOT reject it.
        self.client.force_authenticate(user=self.sales)
        r = self.client.patch(
            f"/api/members/sites/{self.site.pk}/", {"member_code": "SLS-001"}, format="json"
        )
        self.assertEqual(r.status_code, 200)
        self.site.refresh_from_db()
        self.assertEqual(self.site.member_code, "SLS-001")

    def test_finance_cannot_write_member_code_on_synced(self):
        # member_code NOT in Finance's writable set → role-level denial (V5).
        self.client.force_authenticate(user=self.finance)
        r = self.client.patch(
            f"/api/members/sites/{self.site.pk}/", {"member_code": "FIN-001"}, format="json"
        )
        self.assertEqual(r.status_code, 400)


class ProviderFilterTest(TestCase):
    """T54: provider filter on /sites. Cites C41,V56."""

    def setUp(self):
        from django.contrib.auth.models import Group
        from rest_framework.test import APIClient
        from .models import LinkRole, LinkProvider

        self.api = APIClient()
        self.role, _ = LinkRole.objects.get_or_create(name="MAIN")
        self.telkom, _ = LinkProvider.objects.get_or_create(name="TELKOM")
        self.icon, _ = LinkProvider.objects.get_or_create(name="ICON")
        self.biznet, _ = LinkProvider.objects.get_or_create(name="BIZNET")

        self.net_a = Networks.objects.create(name="NetA", network_id="NA")
        self.net_b = Networks.objects.create(name="NetB", network_id="NB")
        self.org_a = Organizations.objects.create(name="OrgA")
        self.org_a.networks.add(self.net_a)
        self.org_b = Organizations.objects.create(name="OrgB")
        self.org_b.networks.add(self.net_b)

        # Site with TWO TELKOM links — V56 duplication trap.
        self.double = Members.objects.create(
            name="Double", member_id="D1", network=self.net_a
        )
        for sid in ("S1", "S2"):
            MemberLink.objects.create(
                sid=sid, member=self.double, role=self.role, provider=self.telkom
            )
        self.icon_site = Members.objects.create(
            name="IconSite", member_id="I1", network=self.net_a
        )
        MemberLink.objects.create(
            sid="S3", member=self.icon_site, role=self.role, provider=self.icon
        )
        self.bare = Members.objects.create(
            name="Bare", member_id="B1", network=self.net_a
        )
        # Another org's site, provider name must not leak into org A's options.
        self.foreign = Members.objects.create(
            name="Foreign", member_id="F1", network=self.net_b
        )
        MemberLink.objects.create(
            sid="S4", member=self.foreign, role=self.role, provider=self.biznet
        )
        # Legacy link with NO provider (pre-C61 blank row) — must stay readable
        # and must never become a filter option (V67).
        MemberLink.objects.create(
            sid="S5", member=self.bare, role=self.role, provider=None
        )

        self.user = User.objects.create_user(
            username="orga", password="pass1234", organization=self.org_a
        )
        self.user.groups.add(Group.objects.get_or_create(name="External")[0])
        self.api.force_authenticate(self.user)

    @staticmethod
    def _ids(response):
        return {row["member_id"] for row in response.json()["results"]}

    def test_single_provider_matches(self):
        r = self.api.get("/api/members/sites/", {"provider": ["ICON"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._ids(r), {"I1"})

    def test_two_links_same_provider_returned_once(self):
        # V56: a bare reverse-FK join would emit D1 twice.
        r = self.api.get("/api/members/sites/", {"provider": ["TELKOM"]})
        self.assertEqual(r.status_code, 200)
        rows = r.json()["results"]
        self.assertEqual([row["member_id"] for row in rows].count("D1"), 1)

    def test_providers_or_within_dimension(self):
        r = self.api.get("/api/members/sites/", {"provider": ["TELKOM", "ICON"]})
        self.assertEqual(self._ids(r), {"D1", "I1"})

    def test_tanpa_link_selects_sites_with_no_links(self):
        # B1 carries a blank-provider link row → it HAS a link, so the sentinel
        # must not pick it up; membership is by row existence, not by value.
        Members.objects.create(name="NoLinks", member_id="N1", network=self.net_a)
        r = self.api.get("/api/members/sites/", {"provider": ["Tanpa Link"]})
        self.assertEqual(self._ids(r), {"N1"})

    def test_tanpa_link_ors_with_named_provider(self):
        Members.objects.create(name="NoLinks", member_id="N1", network=self.net_a)
        r = self.api.get("/api/members/sites/", {"provider": ["Tanpa Link", "ICON"]})
        self.assertEqual(self._ids(r), {"I1", "N1"})

    def test_empty_selection_is_noop(self):
        r = self.api.get("/api/members/sites/", {"provider": []})
        self.assertEqual(self._ids(r), {"D1", "I1", "B1"})

    def test_composes_with_search(self):
        r = self.api.get(
            "/api/members/sites/", {"provider": ["TELKOM", "ICON"], "search": "Icon"}
        )
        self.assertEqual(self._ids(r), {"I1"})

    def test_providers_options_scoped_to_own_org(self):
        r = self.api.get("/api/members/sites/providers/")
        self.assertEqual(r.status_code, 200)
        # "Tanpa Link" sentinel always offered; BIZNET belongs to another org,
        # and the null-provider legacy link contributes no option (V67).
        self.assertEqual(r.json(), ["ICON", "TELKOM", "Tanpa Link"])

    def test_superuser_options_see_all_providers(self):
        boss = User.objects.create_superuser(username="boss", password="pass1234")
        r = self._client_for(boss).get("/api/members/sites/providers/")
        # Blank-provider row is not an option.
        self.assertEqual(r.json(), ["BIZNET", "ICON", "TELKOM", "Tanpa Link"])

    def test_provider_required_on_link_create(self):
        # C63/V67: provider is required at the serializer boundary.
        sites = self._client_for(self.user)
        r = sites.post(
            "/api/members/links/",
            {"member": self.bare.pk, "sid": "S9", "capacity": "10M"},
            format="json",
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn("provider", r.json())

    def test_null_provider_link_serializes(self):
        # V67: legacy null links stay readable, never 500.
        link = MemberLink.objects.get(sid="S5")
        site = self.api.get(f"/api/members/sites/{self.bare.pk}/")
        self.assertEqual(site.status_code, 200)
        rows = {l["id"]: l["provider"] for l in site.json()["member_links"]}
        self.assertIsNone(rows[link.pk])

    def test_lookup_provider_crud_is_superuser_only(self):
        # C61/V65: the fourth lookup table rides the same gate as the others.
        r = self.api.get("/api/members/lookups/provider/")
        self.assertEqual(r.status_code, 403)
        boss = User.objects.create_superuser(username="boss2", password="pass1234")
        r = self._client_for(boss).get("/api/members/lookups/provider/")
        self.assertEqual(r.status_code, 200)
        r = self._client_for(boss).post(
            "/api/members/lookups/provider/", {"name": "MYREP"}, format="json"
        )
        self.assertEqual(r.status_code, 201)
        # V39/V44: no destroy route exists at all.
        r = self._client_for(boss).delete(
            f"/api/members/lookups/provider/{r.json()['id']}/"
        )
        self.assertEqual(r.status_code, 405)

    def _client_for(self, user):
        from rest_framework.test import APIClient

        c = APIClient()
        c.force_authenticate(user)
        return c


class ProviderBreakdownTest(TestCase):
    """T55: provider breakdown on the dashboard. Cites C42-C49,V57."""

    def setUp(self):
        from django.contrib.auth.models import Group
        from rest_framework.test import APIClient
        from .models import LinkRole, LinkProvider

        self.api = APIClient()
        self.role, _ = LinkRole.objects.get_or_create(name="MAIN")
        self.telkom, _ = LinkProvider.objects.get_or_create(name="TELKOM")
        self.icon, _ = LinkProvider.objects.get_or_create(name="ICON")
        self.biznet, _ = LinkProvider.objects.get_or_create(name="BIZNET")

        self.net_a = Networks.objects.create(name="NetA", network_id="NA")
        self.net_b = Networks.objects.create(name="NetB", network_id="NB")
        self.org_a = Organizations.objects.create(name="OrgA")
        self.org_a.networks.add(self.net_a)
        self.org_b = Organizations.objects.create(name="OrgB")
        self.org_b.networks.add(self.net_b)

        # Two links on ONE site: B8 counts distinct SITES per provider, so
        # TELKOM reads 1 for `double` despite 2 link rows (V56/T54 agree).
        self.double = Members.objects.create(
            name="Double", member_id="D1", network=self.net_a
        )
        for sid in ("S1", "S2"):
            MemberLink.objects.create(
                sid=sid, member=self.double, role=self.role, provider=self.telkom
            )
        self.icon_site = Members.objects.create(
            name="IconSite", member_id="I1", network=self.net_a
        )
        MemberLink.objects.create(
            sid="S3", member=self.icon_site, role=self.role, provider=self.icon
        )
        # One site holding BOTH providers — the prod shape (B8) whose two
        # links the footer "titik berprovider" must collapse to one site.
        self.mixed = Members.objects.create(
            name="Mixed", member_id="M1", network=self.net_a
        )
        for provider in (self.icon, self.telkom):
            MemberLink.objects.create(
                sid=f"M-{provider.name}",
                member=self.mixed,
                role=self.role,
                provider=provider,
            )
        # No link at all -> the Tanpa Link row.
        self.bare = Members.objects.create(
            name="Bare", member_id="B1", network=self.net_a
        )
        # Another org's provider must not appear in org A's breakdown.
        self.foreign = Members.objects.create(
            name="Foreign", member_id="F1", network=self.net_b
        )
        MemberLink.objects.create(
            sid="S4", member=self.foreign, role=self.role, provider=self.biznet
        )

        self.user = User.objects.create_user(
            username="breakdown", password="pass1234", organization=self.org_a
        )
        self.user.groups.add(Group.objects.get_or_create(name="External")[0])
        self.api.force_authenticate(self.user)

    def _rows(self, user=None):
        client = self.api
        if user is not None:
            client = self._client_for(user)
        r = client.get("/api/members/sites/stats/")
        self.assertEqual(r.status_code, 200)
        return r.json()["provider_breakdown"]

    def test_counts_distinct_sites_not_link_rows(self):
        # B8: distinct SITES per provider. `double` holds two TELKOM links and
        # counts once (V56/T54 agree); `mixed` holds ICON+TELKOM and counts
        # once under each name.
        rows = {r["provider"]: r["count"] for r in self._rows()}
        self.assertEqual(rows["TELKOM"], 2)  # double + mixed, not 3 rows
        self.assertEqual(rows["ICON"], 2)  # icon_site + mixed

    def test_unlinked_row_is_the_complement_not_a_null_join(self):
        # Partition over org A: 4 sites - 3 carrying a link = 1 bare site.
        rows = {r["provider"]: r["count"] for r in self._rows()}
        self.assertEqual(rows["Tanpa Link"], 1)

    def test_providers_descending_and_no_link_pinned_last(self):
        rows = self._rows()
        # Both names tie at 2, so provider ascending breaks it (C47).
        self.assertEqual([r["provider"] for r in rows], ["ICON", "TELKOM", "Tanpa Link"])

    def test_scoped_to_own_org(self):
        names = [r["provider"] for r in self._rows()]
        self.assertNotIn("BIZNET", names)

    def test_superuser_sees_all_orgs(self):
        boss = User.objects.create_superuser(username="boss2", password="pass1234")
        rows = {r["provider"]: r["count"] for r in self._rows(boss)}
        self.assertEqual(rows["BIZNET"], 1)
        self.assertEqual(rows["TELKOM"], 2)
        self.assertEqual(rows["ICON"], 2)

    def _client_for(self, user):
        from rest_framework.test import APIClient

        c = APIClient()
        c.force_authenticate(user)
        return c


class ProviderBreakdownStatusTest(TestCase):
    """B7+T57: named provider rows count ACTIVE sites only (matching the
    `/sites` grid default) while `Tanpa Link` is the complement against the
    FULL role set, so it agrees with the `Total Situs` card.

    Cites C50,V58,V59. Prod shape: a dismantled site holding provider links
    while an active namesake holds none, so the full role set read
    TELKOM=2/ICON=2 where /sites showed 1/1.
    """

    def setUp(self):
        from django.contrib.auth.models import Group
        from rest_framework.test import APIClient
        from .models import LinkRole, LinkProvider

        self.api = APIClient()
        self.role, _ = LinkRole.objects.get_or_create(name="MAIN")
        self.telkom, _ = LinkProvider.objects.get_or_create(name="TELKOM")
        self.icon, _ = LinkProvider.objects.get_or_create(name="ICON")
        self.net = Networks.objects.create(name="NetS", network_id="NS")
        self.org = Organizations.objects.create(name="OrgS")
        self.org.networks.add(self.net)

        yesterday = timezone.now() - timedelta(days=1)
        # Dismantled site carrying both providers — invisible on /sites.
        self.old = Members.objects.create(
            name="Old", member_id="OLD1", network=self.net, offline_at=yesterday
        )
        # Active site carrying both providers — the only one /sites shows.
        self.new = Members.objects.create(
            name="New", member_id="NEW1", network=self.net
        )
        for site in (self.old, self.new):
            for provider in (self.telkom, self.icon):
                MemberLink.objects.create(
                    sid=f"{site.member_id}-{provider.name}",
                    member=site,
                    role=self.role,
                    provider=provider,
                )
        # One active bare site (counts) and one dismantled bare site (must not).
        Members.objects.create(name="BareActive", member_id="BA1", network=self.net)
        Members.objects.create(
            name="BareOld", member_id="BO1", network=self.net, offline_at=yesterday
        )

        self.user = User.objects.create_user(
            username="status", password="pass1234", organization=self.org
        )
        self.user.groups.add(Group.objects.get_or_create(name="External")[0])
        self.api.force_authenticate(self.user)

    def _rows(self):
        r = self.api.get("/api/members/sites/stats/")
        self.assertEqual(r.status_code, 200)
        return {x["provider"]: x["count"] for x in r.json()["provider_breakdown"]}

    def test_dismantled_site_does_not_inflate_provider_counts(self):
        # Full role set would say 2/2; active-only says 1/1 (the /sites default).
        rows = self._rows()
        self.assertEqual(rows["TELKOM"], 1)
        self.assertEqual(rows["ICON"], 1)

    def test_dismantled_site_without_links_lands_in_tanpa_link(self):
        # T57: a dismantled site holds no CURRENT link, so it has no provider
        # and belongs to the complement. Only `new` (active + linked) is
        # excluded, so 4 sites - 1 = 3.
        self.assertEqual(self._rows()["Tanpa Link"], 3)


class SitesStatusScopeTest(TestCase):
    """T58: the `/sites` list spans ALL statuses by default (C52/C53), while
    `?status=active` stays an explicit opt-in (V25) and export stays
    active-only (C55).

    Cites C52,C53,C55,V25.
    """

    def setUp(self):
        from django.contrib.auth.models import Group
        from rest_framework.test import APIClient

        self.api = APIClient()
        self.net = Networks.objects.create(name="NetZ", network_id="NZ")
        self.org = Organizations.objects.create(name="OrgZ")
        self.org.networks.add(self.net)

        yesterday = timezone.now() - timedelta(days=1)
        # Prod shape: a dismantled site (3704) and an active namesake.
        self.old = Members.objects.create(
            name="Cirebon Dismantled", member_id="SIAB9101",
            network=self.net, address="CPI Cirebon", offline_at=yesterday,
        )
        self.new = Members.objects.create(
            name="Semarang Active", member_id="SIAB9102", network=self.net,
        )

        self.user = User.objects.create_user(
            username="scope", password="pass1234", organization=self.org
        )
        self.user.groups.add(Group.objects.get_or_create(name="External")[0])
        self.api.force_authenticate(self.user)

    @staticmethod
    def _ids(response):
        return {row["member_id"] for row in response.json()["results"]}

    def test_default_list_includes_dismantled_site(self):
        # C52: no ?status= param at all — the dismantled site MUST appear.
        r = self.api.get("/api/members/sites/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._ids(r), {"SIAB9101", "SIAB9102"})

    def test_search_finds_dismantled_site(self):
        # C53: searched scope is the same all-status scope.
        r = self.api.get("/api/members/sites/", {"search": "Cirebon"})
        self.assertEqual(self._ids(r), {"SIAB9101"})

    def test_status_active_is_explicit_opt_in(self):
        # V25: narrowing is still reachable, just no longer the default.
        r = self.api.get("/api/members/sites/", {"status": "active"})
        self.assertEqual(self._ids(r), {"SIAB9102"})

    def test_status_dismantle_returns_only_dismantled(self):
        r = self.api.get("/api/members/sites/", {"status": "dismantle"})
        self.assertEqual(self._ids(r), {"SIAB9101"})

    def test_export_stays_active_only(self):
        # C55: the XLSX download deliberately diverges from the grid.
        import io
        from openpyxl import load_workbook

        r = self.api.get("/api/members/sites/export/")
        self.assertEqual(r.status_code, 200)
        ws = load_workbook(io.BytesIO(r.content)).active
        ids = {str(c.value) for row in ws.iter_rows() for c in row}
        self.assertNotIn("SIAB9101", ids)
        self.assertIn("SIAB9102", ids)


class SdwanBreakdownTest(TestCase):
    """T59: SDWAN package breakdown for the dashboard pie. Cites C58,C59,V61."""

    def setUp(self):
        from rest_framework.test import APIClient

        self.api = APIClient()
        self.lite, _ = SdwanPackage.objects.get_or_create(name="BackOne - SDWAN Lite")
        self.pro, _ = SdwanPackage.objects.get_or_create(name="BackOne - SDWAN Pro")
        self.net = Networks.objects.create(name="NetD", network_id="ND")
        self.org = Organizations.objects.create(name="OrgD")
        self.org.networks.add(self.net)
        yesterday = timezone.now() - timedelta(days=1)

        self.l1 = Members.objects.create(
            name="LiteActive", member_id="L1", network=self.net, sdwan_package=self.lite
        )
        Members.objects.create(
            name="LiteOld",
            member_id="L2",
            network=self.net,
            sdwan_package=self.lite,
            offline_at=yesterday,
        )
        Members.objects.create(
            name="ProActive", member_id="P1", network=self.net, sdwan_package=self.pro
        )
        # No package passed → C59 default lands it on the Tanpa SDWAN row.
        self.bare = Members.objects.create(name="Bare", member_id="B1", network=self.net)

        # Another org's site on the SAME package must not leak into the pie.
        other_net = Networks.objects.create(name="NetOther", network_id="NO")
        other_org = Organizations.objects.create(name="OrgOther")
        other_org.networks.add(other_net)
        Members.objects.create(
            name="Foreign", member_id="F1", network=other_net, sdwan_package=self.lite
        )

        self.user = User.objects.create_user(
            username="sdwan", password="pass1234", organization=self.org
        )
        self.api.force_authenticate(self.user)

    def _stats(self):
        r = self.api.get("/api/members/sites/stats/")
        self.assertEqual(r.status_code, 200)
        return r.json()

    def _rows(self):
        return {x["package"]: x["count"] for x in self._stats()["sdwan_breakdown"]}

    def _ids(self, **params):
        r = self.api.get("/api/members/sites/", params)
        self.assertEqual(r.status_code, 200)
        return {row["member_id"] for row in r.json()["results"]}

    def test_null_package_defaults_to_tanpa_sdwan(self):
        # C59: the model default resolves the row by name, no NULL survives.
        self.assertEqual(self.bare.sdwan_package.name, "BackOne - Tanpa SDWAN")

    def test_slices_partition_the_active_set_exactly(self):
        stats = self._stats()
        rows = {x["package"]: x["count"] for x in stats["sdwan_breakdown"]}
        self.assertEqual(
            rows,
            {"BackOne - SDWAN Lite": 1, "BackOne - SDWAN Pro": 1, "BackOne - Tanpa SDWAN": 1},
        )
        self.assertEqual(sum(rows.values()), stats["online_sites"])
        # V61: pie total is the ACTIVE count, hence below the full role set.
        self.assertEqual(stats["online_sites"], 3)
        self.assertEqual(stats["total_sites"], 4)

    def test_dismantled_site_excluded_and_scoped_to_own_org(self):
        rows = self._rows()
        self.assertEqual(rows["BackOne - SDWAN Lite"], 1)  # L2 and F1 both absent
        self.assertNotIn("Foreign", rows)

    def test_sdwan_filter_is_exact_match_and_composes(self):
        # Bare grid spans all statuses (C52) → both Lite sites.
        self.assertEqual(self._ids(sdwan="BackOne - SDWAN Lite"), {"L1", "L2"})
        # V62: the slice link narrows to active so the count matches the pie.
        self.assertEqual(
            self._ids(sdwan="BackOne - SDWAN Lite", status="active"), {"L1"}
        )
        # Composes with search rather than replacing it (V56's rule).
        self.assertEqual(self._ids(sdwan="BackOne - SDWAN Lite", search="ProActive"), set())

    def test_unknown_sdwan_value_yields_empty_grid(self):
        self.assertEqual(self._ids(sdwan="BackOne - Nope"), set())

    def test_blank_sdwan_is_a_noop(self):
        self.assertEqual(self._ids(sdwan=""), {"L1", "L2", "P1", "B1"})

    def test_create_via_api_without_package_lands_on_default(self):
        # C59/V61: the FE omits the key when nothing is selected, so the model
        # default must apply — an explicit null would recreate a NULL row.
        # Create is Support/superuser-only (sees_all_sites), so re-auth the
        # setUp client for this test alone.
        boss = User.objects.create_superuser(username="boss3", password="pass1234")
        self.api.force_authenticate(boss)
        r = self.api.post(
            "/api/members/sites/",
            {"name": "Fresh", "member_id": "FR1", "network": self.net.pk},
            format="json",
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(
            Members.objects.get(member_id="FR1").sdwan_package.name,
            "BackOne - Tanpa SDWAN",
        )

    def test_backfill_migration_moves_nulls_to_tanpa_sdwan(self):
        # C59: exercise the migration's own function over prod-shaped NULLs, so
        # the backfill predicate stays proven independently of the model default.
        from django.apps import apps as global_apps
        from importlib import import_module

        backfill = import_module(
            "members.migrations.0014_members_sdwan_package_default"
        ).backfill_null_sdwan

        nulled = Members.objects.filter(member_id__in=["L1", "P1"])
        nulled.update(sdwan_package=None)
        self.assertEqual(Members.objects.filter(sdwan_package__isnull=True).count(), 2)

        backfill(global_apps, None)

        self.assertEqual(Members.objects.filter(sdwan_package__isnull=True).count(), 0)
        self.assertEqual(
            Members.objects.get(member_id="L1").sdwan_package.name,
            "BackOne - Tanpa SDWAN",
        )


class TopNetworksTest(TestCase):
    """T63: the dashboard `Top Networks` card lists EVERY site-bearing network.

    Cites C60,V63. The card caps its rendering at 10 rows behind a collapsible
    trigger, but the payload must carry all of them — the FE cannot reveal what
    the API truncated.
    """

    def setUp(self):
        from rest_framework.test import APIClient

        self.api = APIClient()
        self.org = Organizations.objects.create(name="OrgTN")

        # 12 networks in this org each holding one site — more than the 10 the
        # card renders inline, so a surviving [:10] slice is observable.
        self.nets = []
        for i in range(12):
            net = Networks.objects.create(name=f"Net{i:02d}", network_id=f"N{i:02d}")
            self.org.networks.add(net)
            Members.objects.create(name=f"Site{i:02d}", member_id=f"S{i:02d}", network=net)
            self.nets.append(net)

        # A network with zero sites must stay out: the card ranks by share of
        # `total_sites`, so a 0-site row could only ever render `0 (0%)`.
        self.empty_net = Networks.objects.create(name="NetEmpty", network_id="NE")
        self.org.networks.add(self.empty_net)

        # Another org's network must not leak in (C48).
        other_net = Networks.objects.create(name="NetForeign", network_id="NF")
        other_org = Organizations.objects.create(name="OrgTNForeign")
        other_org.networks.add(other_net)
        Members.objects.create(name="Foreign", member_id="F1", network=other_net)

        self.user = User.objects.create_user(
            username="topnets", password="pass1234", organization=self.org
        )
        self.api.force_authenticate(self.user)

    def _stats(self):
        r = self.api.get("/api/members/sites/stats/")
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_payload_carries_every_network_not_just_ten(self):
        rows = self._stats()["top_networks"]
        self.assertEqual(len(rows), 12)
        self.assertEqual({r["name"] for r in rows}, {n.name for n in self.nets})

    def test_rows_carry_the_network_id_for_the_drill_down(self):
        rows = self._stats()["top_networks"]
        self.assertEqual(
            {r["id"] for r in rows},
            {n.pk for n in self.nets},
        )

    def test_rows_partition_total_sites(self):
        stats = self._stats()
        self.assertEqual(sum(r["sites"] for r in stats["top_networks"]), stats["total_sites"])

    def test_zero_site_network_excluded(self):
        names = {r["name"] for r in self._stats()["top_networks"]}
        self.assertNotIn("NetEmpty", names)

    def test_other_org_network_excluded(self):
        names = {r["name"] for r in self._stats()["top_networks"]}
        self.assertNotIn("NetForeign", names)

    def test_row_count_equals_the_grid_it_links_to(self):
        # V63: a row and `/sites?network=<id>` must report the same number. The
        # link carries no `status`, because the card spans the FULL role set
        # (unlike the active-only pie slices of V62).
        for row in self._stats()["top_networks"]:
            r = self.api.get("/api/members/sites/", {"network": row["id"]})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["count"], row["sites"], row["name"])


class NetworkGroupFilterTest(TestCase):
    """T68: network-group filtering on /sites + the dashboard. Cites C65-C69,V68-V72."""

    def setUp(self):
        from django.contrib.auth.models import Group
        from rest_framework.test import APIClient
        from networks.models import NetworksGroup
        from .models import LinkRole, LinkProvider

        self.api = APIClient()
        self.role, _ = LinkRole.objects.get_or_create(name="MAIN")
        self.telkom, _ = LinkProvider.objects.get_or_create(name="TELKOM")

        self.org_a = Organizations.objects.create(name="OrgA")
        self.org_b = Organizations.objects.create(name="OrgB")
        self.grp_a = NetworksGroup.objects.create(name="Jawa Barat")
        self.grp_b = NetworksGroup.objects.create(name="Jawa Timur")
        self.grp_foreign = NetworksGroup.objects.create(name="Foreign Group")
        self.grp_empty = NetworksGroup.objects.create(name="No Sites")

        # Org A: one grouped network, one ungrouped network / "Jawa Barat" the left arm.
        self.net_grouped = Networks.objects.create(
            name="NetGrouped", network_id="NG", network_group=self.grp_a
        )
        self.net_bare = Networks.objects.create(name="NetBare", network_id="NB")
        self.org_a.networks.add(self.net_grouped, self.net_bare)
        # Org B holds the other two groups.
        self.net_b = Networks.objects.create(
            name="NetB", network_id="NB2", network_group=self.grp_b
        )
        self.net_foreign = Networks.objects.create(
            name="NetForeign", network_id="NF", network_group=self.grp_foreign
        )
        self.org_b.networks.add(self.net_b, self.net_foreign)

        # Via the network FK only.
        self.via_network = Members.objects.create(
            name="ViaNetwork", member_id="V1", network=self.net_grouped
        )
        # Via the direct M2M only — the leg a network-only rule would miss (C66).
        self.via_m2m = Members.objects.create(
            name="ViaM2M", member_id="V2", network=self.net_bare
        )
        self.grp_a.member_sites.add(self.via_m2m)
        # Through BOTH legs — the duplication trap (V56/V68).
        self.doubled = Members.objects.create(
            name="Doubled", member_id="V3", network=self.net_grouped
        )
        self.grp_a.member_sites.add(self.doubled)
        # No group at all → the sentinel.
        self.ungrouped = Members.objects.create(
            name="Ungrouped", member_id="U1", network=self.net_bare
        )
        # Second ungrouped org-A site that CARRIES a link and is dismantled, so
        # the same group selection proves both V71 halves at once.
        self.dead = Members.objects.create(
            name="Dead", member_id="U2", network=self.net_bare,
            offline_at=timezone.now() - timedelta(days=1),
        )
        MemberLink.objects.create(
            sid="SD", member=self.dead, role=self.role, provider=self.telkom
        )
        # Org B site inside org A's group name space is impossible (names differ);
        # org B sites exist to prove the org fence.
        Members.objects.create(name="Foreign", member_id="F1", network=self.net_foreign)

        self.user = User.objects.create_user(
            username="groupa", password="pass1234", organization=self.org_a
        )
        self.user.groups.add(Group.objects.get_or_create(name="External")[0])
        self.api.force_authenticate(self.user)

    @staticmethod
    def _ids(response):
        return {row["member_id"] for row in response.json()["results"]}

    def _stats(self, **params):
        r = self.api.get("/api/members/sites/stats/", params)
        self.assertEqual(r.status_code, 200)
        return r.json()

    # --- V68: one definition of membership, both legs, no duplication -------

    def test_direct_m2m_site_is_a_member(self):
        r = self.api.get("/api/members/sites/", {"group": ["Jawa Barat"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._ids(r), {"V1", "V2", "V3"})

    def test_site_on_both_legs_appears_once(self):
        # V56/V68: a bare reverse-FK join would emit V3 twice, inflating the
        # C13 page count and `total_sites`.
        r = self.api.get("/api/members/sites/", {"group": ["Jawa Barat"]})
        self.assertEqual(r.json()["count"], 3)
        rows = r.json()["results"]
        self.assertEqual([row["member_id"] for row in rows].count("V3"), 1)

    def test_grid_count_equals_the_stats_row(self):
        # V68: the card and the grid it opens must report the same number.
        row = {g["network_group"]: g for g in self._stats()["group_aggregates"]}[
            "Jawa Barat"
        ]
        r = self.api.get("/api/members/sites/", {"group": ["Jawa Barat"]})
        self.assertEqual(r.json()["count"], row["total_sites"])

    # --- V69: named groups + sentinel partition the role set ----------------

    def test_tanpa_group_selects_only_ungrouped_sites(self):
        r = self.api.get("/api/members/sites/", {"group": ["Tanpa Group"]})
        self.assertEqual(self._ids(r), {"U1", "U2"})

    def test_named_selection_never_includes_ungrouped(self):
        r = self.api.get("/api/members/sites/", {"group": ["Jawa Barat"]})
        self.assertNotIn("U1", self._ids(r))
        self.assertNotIn("U2", self._ids(r))

    def test_sentinel_ors_with_a_named_group(self):
        r = self.api.get("/api/members/sites/", {"group": ["Jawa Barat", "Tanpa Group"]})
        self.assertEqual(self._ids(r), {"V1", "V2", "V3", "U1", "U2"})

    def test_group_aggregates_partition_total_sites(self):
        stats = self._stats()
        self.assertEqual(
            sum(g["total_sites"] for g in stats["group_aggregates"]),
            stats["total_sites"],
        )

    def test_ungrouped_site_moves_into_the_sentinel_when_its_network_is_ungrouped(self):
        # V69: `Networks.network_group` is SET_NULL, so the site must leave the
        # named row and land in the sentinel — not vanish.
        self.net_grouped.network_group = None
        self.net_grouped.save()
        rows = {g["network_group"]: g["total_sites"] for g in self._stats()["group_aggregates"]}
        # V1 reached the group only through the network FK, so it must land in
        # the sentinel; V2/V3 keep their direct M2M attachment.
        self.assertEqual(rows["Jawa Barat"], 2)
        self.assertEqual(rows["Tanpa Group"], 3)

    def test_sentinel_row_is_last_and_never_a_networksgroup_row(self):
        from networks.models import NetworksGroup

        names = [g["network_group"] for g in self._stats()["group_aggregates"]]
        self.assertEqual(names[-1], "Tanpa Group")
        self.assertFalse(NetworksGroup.objects.filter(name="Tanpa Group").exists())

    # --- V70: composes, never replaces; empty is a no-op --------------------

    def test_empty_selection_is_noop(self):
        r = self.api.get("/api/members/sites/", {"group": []})
        self.assertEqual(self._ids(r), {"V1", "V2", "V3", "U1", "U2"})

    def test_blank_group_value_is_dropped(self):
        r = self.api.get("/api/members/sites/", {"group": [""]})
        self.assertEqual(self._ids(r), {"V1", "V2", "V3", "U1", "U2"})

    def test_unknown_group_name_yields_an_empty_grid(self):
        # Never the unfiltered qs — a typed name must not silently widen.
        r = self.api.get("/api/members/sites/", {"group": ["Nope"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["count"], 0)

    def test_composes_with_status(self):
        r = self.api.get("/api/members/sites/", {"group": ["Tanpa Group"], "status": "active"})
        self.assertEqual(self._ids(r), {"U1"})

    # --- V71: narrows the card, never changes what it counts ----------------

    def test_stats_narrow_to_the_selection(self):
        stats = self._stats(group=["Jawa Barat"])
        self.assertEqual(stats["total_sites"], 3)
        self.assertEqual(stats["online_sites"], 3)

    def test_group_selection_still_counts_the_dismantled_site(self):
        stats = self._stats(group=["Tanpa Group"])
        self.assertEqual(stats["total_sites"], 2)
        self.assertEqual(stats["online_sites"], 1)

    def test_provider_card_stays_active_only_under_a_group_selection(self):
        # V71 + C50/V58: the group filter narrows the scope, it does not flip
        # the provider card to the full role set — the dismantled site holds a
        # TELKOM link yet must contribute no named row.
        stats = self._stats(group=["Tanpa Group"])
        self.assertEqual([r["provider"] for r in stats["provider_breakdown"]], ["Tanpa Link"])
        self.assertEqual(stats["provider_breakdown"][0]["count"], 2)

    def test_dashboard_option_list_survives_a_selection(self):
        # C65/V71: `group_aggregates` feeds the picker itself, so selecting one
        # group must not erase the others from the dropdown.
        names = [g["network_group"] for g in self._stats(group=["Jawa Barat"])["group_aggregates"]]
        self.assertEqual(names, ["Jawa Barat", "Tanpa Group"])

    # --- V72: org fence, sentinel always offered, no gating -----------------

    def test_groups_action_is_scoped_to_own_org(self):
        r = self.api.get("/api/members/sites/groups/")
        self.assertEqual(r.status_code, 200)
        # "Foreign Group" and "Jawa Timur" hold no org-A site; "No Sites" holds
        # none at all; the sentinel is always offered (C68/V72).
        self.assertEqual(r.json(), ["Jawa Barat", "Tanpa Group"])

    def test_groups_action_has_no_external_gate(self):
        # C69/V72: the External viewer is the one this test authenticates as.
        self.assertEqual(self.api.get("/api/members/sites/groups/").status_code, 200)

    def test_org_group_name_does_not_leak_into_aggregates(self):
        names = [g["network_group"] for g in self._stats()["group_aggregates"]]
        self.assertNotIn("Foreign Group", names)
        self.assertNotIn("Jawa Timur", names)

    def test_superuser_sees_every_group(self):
        boss = User.objects.create_superuser(username="bossg", password="pass1234")
        from rest_framework.test import APIClient

        c = APIClient()
        c.force_authenticate(boss)
        r = c.get("/api/members/sites/groups/")
        self.assertEqual(
            # "Jawa Timur" holds no site at all, so it is correctly absent (C68).
            r.json(), ["Foreign Group", "Jawa Barat", "Tanpa Group"]
        )


class SitesXlsxImportTest(TestCase):
    """T75/T76: the XLSX round-trip importer. Cites C71-C74,V74-V77."""

    SITE_HEADERS = ["Member ID", "Name", "Address", "Service Line", "IP Address", "Notes"]
    LINK_HEADERS = ["Member ID", "Link ID", "Role", "Service", "Provider", "CID", "SID"]

    def setUp(self):
        from django.contrib.auth.models import Group
        from rest_framework.test import APIClient

        from .models import LinkProvider, LinkRole, Links

        self.client = APIClient()
        org = Organizations.objects.create(name="Org")
        net = Networks.objects.create(name="Net", network_id="NET1")
        org.networks.add(net)
        self.boss = User.objects.create_superuser(username="boss", password="pass1234")
        self.finance = User.objects.create_user(
            username="fin", password="pass1234", organization=org
        )
        self.finance.groups.add(Group.objects.get_or_create(name="Finance")[0])
        self.site = Members.objects.create(
            name="Synced Site", member_id="S1", is_manual=False, network=net, ip_address="10.0.0.1"
        )
        LinkRole.objects.get_or_create(name="MAIN")
        LinkProvider.objects.get_or_create(name="TELKOM")
        self.service = Links.objects.create(name="SVC")
        self.link = MemberLink.objects.create(
            member=self.site, role=LinkRole.objects.get(name="MAIN"),
            provider=LinkProvider.objects.get(name="TELKOM"), service=self.service, sid="OLD",
        )

    def _book(self, sites=None, links=None, site_headers=None, link_headers=None):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.title = "Sites"
        ws.append(site_headers or self.SITE_HEADERS)
        for row in sites or []:
            ws.append(row)
        lws = wb.create_sheet("Links")
        lws.append(link_headers or self.LINK_HEADERS)
        for row in links or []:
            lws.append(row)
        buf = io.BytesIO()
        wb.save(buf)
        return SimpleUploadedFile("sites.xlsx", buf.getvalue())

    def _post(self, action, **kw):
        self.client.force_authenticate(user=self.boss)
        return self.client.post(
            f"/api/members/sites/import/{action}/", {"file": self._book(**kw)}, format="multipart"
        )

    def test_non_superuser_is_rejected_by_both_actions(self):
        # V76: DRF is the boundary; the FE gate is cosmetic.
        self.client.force_authenticate(user=self.finance)
        for action in ("preview", "apply"):
            r = self.client.post(
                f"/api/members/sites/import/{action}/",
                {"file": self._book(sites=[["S1", "Synced Site", "", "", "10.0.0.1", ""]])},
                format="multipart",
            )
            self.assertEqual(r.status_code, 403)

    def test_preview_reports_counts_and_writes_nothing(self):
        r = self._post(
            "preview",
            sites=[["S1", "Renamed", "", "", "10.9.9.9", "note"]],
            links=[["S1", self.link.pk, "MAIN", "SVC", "TELKOM", "", "NEW"]],
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["problems"], [])
        # C73: per-sheet counts, and only the writable columns count. `Name` is
        # core on a synced site, so it is skipped silently, not counted, not
        # rejected.
        self.assertEqual(body["changed"], {"Sites": 2, "Links": 1})
        self.assertEqual(body["rows"], [["Sites", 2, 2], ["Links", 2, 1]])
        self.site.refresh_from_db()
        self.link.refresh_from_db()
        self.assertEqual(self.site.ip_address, "10.0.0.1")
        self.assertEqual(self.link.sid, "OLD")

    def test_apply_writes_and_skips_core_columns_on_synced_site(self):
        r = self._post(
            "apply",
            sites=[["S1", "Renamed", "New Addr", "", "10.9.9.9", "note"]],
            links=[["S1", self.link.pk, "MAIN", "SVC", "TELKOM", "", "NEW"]],
        )
        self.assertEqual(r.status_code, 200)
        self.site.refresh_from_db()
        self.link.refresh_from_db()
        self.assertEqual(self.site.ip_address, "10.9.9.9")
        self.assertEqual(self.site.notes, "note")
        self.assertEqual(self.link.sid, "NEW")
        # V75: core columns (name/address) are neither applied nor rejected on
        # a synced site — every superuser export carries them.
        self.assertEqual(self.site.name, "Synced Site")
        self.assertEqual(self.site.address, None)

    def test_blank_cell_clears_existing_row_and_new_link_still_requires_provider(self):
        r = self._post("apply", sites=[["S1", "Synced Site", "", "", "", ""]], links=[])
        self.assertEqual(r.status_code, 200)
        self.site.refresh_from_db()
        self.assertEqual(self.site.ip_address, None)
        # C74: on an EXISTING link row (`Link ID` filled) a blank cell clears
        # the column to NULL — the export writes blanks for legacy links.
        r = self._post("apply", links=[["S1", self.link.pk, "", "", "", "", "X"]])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["problems"], [])
        self.link.refresh_from_db()
        self.assertIsNone(self.link.role)
        self.assertIsNone(self.link.service)
        self.assertIsNone(self.link.provider)
        self.assertEqual(self.link.sid, "X")
        # …but a NEW link (empty `Link ID`) still needs its provider (C63/V67).
        r = self._post("apply", links=[["S1", "", "MAIN", "SVC", "", "", "X2"]])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(MemberLink.objects.filter(sid="X2").count(), 0)

    def test_apply_rejects_whole_file_when_a_row_is_clean_but_another_is_not(self):
        r = self._post(
            "apply",
            sites=[["S1", "Synced Site", "", "", "10.9.9.9", ""]],
            links=[["S1", "", "MAIN", "SVC", "TELKOM-X", "", "X"]],
        )
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.json()["problems"])
        self.site.refresh_from_db()
        self.assertEqual(self.site.ip_address, "10.0.0.1")  # the clean row too

    def test_missing_provider_column_rejects_but_unknown_column_imports(self):
        # V77: a missing `Provider` column would silently clear every provider,
        # so the whole file is rejected — even though the row it carries would
        # otherwise be an ordinary blank-means-clear update.
        r = self._post(
            "apply",
            links=[["S1", self.link.pk, "MAIN", "SVC", "TELKOM", "X"]],
            link_headers=["Member ID", "Link ID", "Role", "Service", "CID", "SID"],
        )
        self.assertEqual(r.status_code, 400)
        self.link.refresh_from_db()
        self.assertEqual(self.link.provider.name, "TELKOM")
        # …while an unrecognized extra column is ignored and the file imports.
        r = self._post(
            "apply",
            sites=[["S1", "Synced Site", "", "", "10.9.9.9", "note", "zzz"]],
            site_headers=self.SITE_HEADERS + ["Future Col"],
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["problems"], [])

    def test_reimport_of_unchanged_file_reports_no_change_and_writes_nothing(self):
        r = self._post(
            "apply",
            links=[["S1", self.link.pk, "MAIN", "SVC", "TELKOM", "", "OLD"]],
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["changed"], {"Sites": 0, "Links": 0})
        self.assertEqual(r.json()["rows"], [])

    def test_unknown_member_id_and_open_link_id_create(self):
        # C71: a row naming no site is rejected — import never creates sites.
        r = self._post("apply", sites=[["NOPE", "X", "", "", "", ""]])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Members.objects.filter(member_id="NOPE").count(), 0)
        # C71/V74: an empty `Link ID` always creates a link, never matched by role.
        r = self._post("apply", links=[["S1", "", "MAIN", "SVC", "TELKOM", "", "BRAND-NEW"]])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(MemberLink.objects.filter(sid="BRAND-NEW").count(), 1)
        self.assertTrue(MemberLink.objects.filter(pk=self.link.pk, sid="OLD").exists())

    def test_role_gate_applies_to_whatever_caller_reaches_it(self):
        # V75: the gate is the same `writable_fields` set the web API uses, so a
        # Finance-only caller importing `ip_address` changes nothing and is not
        # rejected for it. (HTTP is superuser-only, so drive the gate directly.)
        from types import SimpleNamespace

        from .apis import _apply_workbook

        request = SimpleNamespace(user=self.finance, method="POST")
        upload = self._book(sites=[["S1", "Synced Site", "", "", "10.9.9.9", "fin-note"]])
        problems, changed, rows, writes = _apply_workbook(request, upload)
        self.assertEqual(problems, [])
        for write in writes:
            write()
        self.site.refresh_from_db()
        self.assertEqual(self.site.ip_address, "10.0.0.1")  # not writable for Finance
        self.assertEqual(self.site.notes, "fin-note")  # writable for Finance
        self.assertEqual(changed, {"Sites": 1, "Links": 0})
        self.assertEqual(rows, [["Sites", 2, 1]])

    def test_project_number_survives_the_round_trip_and_a_blank_cell_clears_it(self):
        # V78/B12: the export writes `Project Number`, so the importer must read
        # it back — an unread column silently dropped every edit behind a green
        # preview.
        headers = self.SITE_HEADERS + ["Project Number"]
        self.site.project_number = "PRJ-1"
        self.site.save()
        r = self._post(
            "apply", sites=[["S1", "Synced Site", "", "", "10.0.0.1", "", "PRJ-2"]], site_headers=headers
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["changed"]["Sites"], 1)
        self.site.refresh_from_db()
        self.assertEqual(self.site.project_number, "PRJ-2")
        r = self._post("apply", sites=[["S1", "Synced Site", "", "", "10.0.0.1", "", ""]], site_headers=headers)
        self.assertEqual(r.status_code, 200)
        self.site.refresh_from_db()
        self.assertIsNone(self.site.project_number)


class SiteChangeLogTest(TestCase):
    """V81: append-only, human-only field-level log. Cites C79, T82."""

    def setUp(self):
        from django.contrib.auth.models import Group
        from rest_framework.test import APIClient

        from .models import LinkProvider, LinkRole, Links

        self.client = APIClient()
        org = Organizations.objects.create(name="Org")
        net = Networks.objects.create(name="Net", network_id="NET1")
        org.networks.add(net)
        self.boss = User.objects.create_superuser(username="boss", password="pass1234")
        self.sales = User.objects.create_user(username="sales", password="pass1234", organization=org)
        self.sales.groups.add(Group.objects.get_or_create(name="Sales")[0])
        self.external = User.objects.create_user(username="ext", password="pass1234", organization=org)
        self.external.groups.add(Group.objects.get_or_create(name="External")[0])
        self.site = Members.objects.create(
            name="Synced Site", member_id="S1", is_manual=False, network=net, ip_address="10.0.0.1"
        )
        LinkRole.objects.get_or_create(name="MAIN")
        LinkProvider.objects.get_or_create(name="TELKOM")
        self.service = Links.objects.create(name="SVC")
        self.link = MemberLink.objects.create(
            member=self.site,
            role=LinkRole.objects.get(name="MAIN"),
            provider=LinkProvider.objects.get(name="TELKOM"),
            capacity="100M",
            sid="OLD",
            service=self.service,
        )

    def test_serializer_update_logs_only_the_changed_fields(self):
        from .models import SiteChangeLog

        self.client.force_authenticate(user=self.boss)
        r = self.client.patch(f"/api/members/sites/{self.site.pk}/", {"ip_address": "10.9.9.9"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            list(SiteChangeLog.objects.values_list("field", "old_value", "new_value")),
            [("ip_address", "10.0.0.1", "10.9.9.9")],
        )
        # An edit that changes nothing appends nothing.
        self.client.patch(f"/api/members/sites/{self.site.pk}/", {"ip_address": "10.9.9.9"}, format="json")
        self.assertEqual(SiteChangeLog.objects.count(), 1)

    def test_link_delete_logs_every_populated_field(self):
        from .models import SiteChangeLog

        self.client.force_authenticate(user=self.sales)
        r = self.client.delete(f"/api/members/links/{self.link.pk}/")
        self.assertEqual(r.status_code, 204)
        logged = dict(
            (f, (old, new))
            for f, old, new in SiteChangeLog.objects.values_list("field", "old_value", "new_value")
        )
        self.assertEqual(logged["sid"], ("OLD", None))
        self.assertEqual(logged["capacity"], ("100M", None))
        self.assertEqual(logged["provider"], ("TELKOM", None))
        self.assertIsNone(logged["role"][1])
        # Lookups log their name, not the pk - the log is meant to be read.
        self.assertEqual(logged["service"], ("SVC", None))
        self.assertEqual(SiteChangeLog.objects.first().action, "delete")

    def test_import_stamps_one_batch_id_on_every_row_it_writes(self):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import Workbook

        from .models import SiteChangeLog

        wb = Workbook()
        ws = wb.active
        ws.title = "Sites"
        ws.append(["Member ID", "IP Address", "Notes"])
        ws.append(["S1", "10.9.9.9", "imp"])
        lws = wb.create_sheet("Links")
        lws.append(["Member ID", "Link ID", "Role", "Service", "Provider", "CID", "SID"])
        lws.append(["S1", self.link.pk, "MAIN", "SVC", "TELKOM", "100M", "NEW"])
        buf = io.BytesIO()
        wb.save(buf)
        self.client.force_authenticate(user=self.boss)
        r = self.client.post(
            "/api/members/sites/import/apply/",
            {"file": SimpleUploadedFile("sites.xlsx", buf.getvalue())},
            format="multipart",
        )
        self.assertEqual(r.status_code, 200)
        rows = SiteChangeLog.objects.all()
        self.assertEqual(rows.count(), 3)
        self.assertEqual(len(set(rows.values_list("batch_id", flat=True))), 1)
        self.assertIsNotNone(rows.first().batch_id)
        self.assertEqual(set(rows.values_list("action", flat=True)), {"import"})

    def test_sync_data_adds_zero_rows(self):
        # V81: the hourly upsert is not a person. Drive the real sync against a
        # mocked upstream and assert the log stayed empty even though the site changed.
        from unittest.mock import MagicMock, patch

        from .models import SiteChangeLog
        from .utils import get_members_by_net

        payload = [
            {
                "name": "Renamed By Sync",
                "description": "",
                "member_id": "S1",
                "address": "New Addr",
                "location": "",
                "online_at": None,
                "offline_at": None,
                "mobile_number_first": "0812",
                "quota_first": "1,2,3",
            }
        ]
        with patch("members.utils.requests.get") as get:
            get.return_value = MagicMock(json=lambda: payload)
            get_members_by_net("http://upstream", "NET1")
        self.site.refresh_from_db()
        self.assertEqual(self.site.address, "New Addr")
        self.assertEqual(SiteChangeLog.objects.count(), 0)

    def test_external_gets_403_from_both_history_endpoints(self):
        self.client.force_authenticate(user=self.external)
        self.assertEqual(self.client.get(f"/api/members/sites/{self.site.pk}/history/").status_code, 403)
        self.assertEqual(self.client.get("/api/members/sites/history/").status_code, 403)

    def test_internal_roles_read_both_endpoints(self):
        self.client.force_authenticate(user=self.boss)
        self.client.patch(f"/api/members/sites/{self.site.pk}/", {"ip_address": "10.9.9.9"}, format="json")
        one = self.client.get(f"/api/members/sites/{self.site.pk}/history/")
        self.assertEqual(one.status_code, 200)
        self.assertEqual(one.json()[0]["field"], "ip_address")
        self.assertEqual(one.json()[0]["user"], "boss")
        whole = self.client.get("/api/members/sites/history/?action=update&user=boss")
        self.assertEqual(whole.status_code, 200)
        self.assertEqual(whole.json()["count"], 1)
        self.assertEqual(whole.json()["results"][0]["site"], "Synced Site")


class LinkActivatedAtTest(TestCase):
    """C83/V85/V86: each MemberLink owns its activation date. Cites T89."""

    def setUp(self):
        from django.contrib.auth.models import Group
        from rest_framework.test import APIClient
        from .models import LinkProvider, LinkRole, Links

        self.client = APIClient()
        self.boss = User.objects.create_superuser(username="boss", password="pass1234")
        net = Networks.objects.create(name="Net", network_id="NET1")
        self.site = Members.objects.create(
            name="Site", member_id="S1", network=net, online_at=timezone.localdate() - timedelta(days=30)
        )
        self.bare = Members.objects.create(name="Bare", member_id="S2", network=net)
        LinkRole.objects.get_or_create(name="MAIN")
        LinkProvider.objects.get_or_create(name="TELKOM")
        self.service = Links.objects.create(name="SVC")
        self.link = MemberLink.objects.create(
            member=self.site, provider=LinkProvider.objects.get(name="TELKOM"), sid="S1L"
        )
        self.client.force_authenticate(user=self.boss)

    def test_create_without_date_stores_local_today(self):
        r = self.client.post(
            "/api/members/links/",
            {"member": self.bare.pk, "provider": "TELKOM", "sid": "S9"},
            format="json",
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["activated_at"], timezone.localdate().isoformat())

    def test_explicit_null_on_create_stays_null_and_renders_serialized(self):
        r = self.client.post(
            "/api/members/links/",
            {"member": self.bare.pk, "provider": "TELKOM", "sid": "S9", "activated_at": None},
            format="json",
        )
        self.assertEqual(r.status_code, 201)
        self.assertIsNone(r.json()["activated_at"])

    def test_create_with_date_keeps_it(self):
        r = self.client.post(
            "/api/members/links/",
            {"member": self.bare.pk, "provider": "TELKOM", "sid": "S9", "activated_at": "2025-01-02"},
            format="json",
        )
        self.assertEqual(r.json()["activated_at"], "2025-01-02")

    def test_patch_absent_keeps_value_and_null_clears(self):
        self.link.activated_at = timezone.localdate()
        self.link.save(update_fields=["activated_at"])
        r = self.client.patch(
            f"/api/members/links/{self.link.pk}/", {"sid": "S2L"}, format="json"
        )
        self.assertEqual(r.status_code, 200)
        self.link.refresh_from_db()
        self.assertEqual(self.link.activated_at, timezone.localdate())
        r = self.client.patch(
            f"/api/members/links/{self.link.pk}/", {"activated_at": None}, format="json"
        )
        self.assertEqual(r.status_code, 200)
        self.link.refresh_from_db()
        self.assertIsNone(self.link.activated_at)

    def test_backfill_copies_site_online_at_and_leaves_no_online_at_null(self):
        import importlib
        from django.apps import apps

        mod = importlib.import_module("members.migrations.0017_memberlink_activated_at")
        mod.backfill_from_site(apps, None)
        self.link.refresh_from_db()
        self.assertEqual(self.link.activated_at, self.site.online_at)
        other = MemberLink.objects.create(
            member=self.bare, provider=self.link.provider, sid="S3L"
        )
        mod.backfill_from_site(apps, None)
        other.refresh_from_db()
        self.assertIsNone(other.activated_at)

    def test_create_and_delete_log_activated_at(self):
        from .models import SiteChangeLog

        r = self.client.post(
            "/api/members/links/",
            {"member": self.bare.pk, "provider": "TELKOM", "sid": "S9", "activated_at": "2025-01-02"},
            format="json",
        )
        link_id = r.json()["id"]
        self.assertEqual(
            SiteChangeLog.objects.filter(field="activated_at").count(),
            1,
        )
        self.client.delete(f"/api/members/links/{link_id}/")
        deleted = SiteChangeLog.objects.filter(field="activated_at", action="delete").first()
        self.assertIsNotNone(deleted)
        self.assertEqual(deleted.old_value, "2025-01-02")


class ProviderLookupAmNameTest(TestCase):
    """C84/V87/V88/V90: am_name on LinkProvider. Cites T93."""

    def setUp(self):
        from rest_framework.test import APIClient
        self.client = APIClient()
        self.boss = User.objects.create_superuser(username="boss", password="pass1234")
        self.client.force_authenticate(user=self.boss)

    def test_provider_lookup_accepts_am_name(self):
        from .models import LinkProvider

        r = self.client.post(
            "/api/members/lookups/provider/",
            {"name": "ICON-AM-BUDI", "am_name": "AM Budi"},
            format="json",
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["am_name"], "AM Budi")
        r = self.client.patch(
            f"/api/members/lookups/provider/{r.json()['id']}/",
            {"am_name": "AM Sari"},
            format="json",
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(LinkProvider.objects.get(name="ICON-AM-BUDI").am_name, "AM Sari")
        # Blank am_name accepted, stored empty string.
        r = self.client.post("/api/members/lookups/provider/", {"name": "AMTEST-NULL", "am_name": ""}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["am_name"], "")

    def test_other_lookups_payload_is_id_name_only(self):
        r = self.client.post("/api/members/lookups/role/", {"name": "AMROLE"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(set(r.json()), {"id", "name"})
        r = self.client.get("/api/members/lookups/role/")
        self.assertTrue(all(set(row) == {"id", "name"} for row in r.json()["results"]))

    def test_options_provider_am_map(self):
        from .models import LinkProvider

        LinkProvider.objects.update_or_create(name="ICON", defaults={"am_name": "AM Budi"})
        LinkProvider.objects.update_or_create(name="TELKOM", defaults={"am_name": None})
        r = self.client.get("/api/members/options/")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["provider"], sorted(body["provider"]))
        self.assertIn("ICON", body["provider"])
        self.assertIn("TELKOM", body["provider"])
        self.assertEqual(body["provider_am"], {"ICON": "AM Budi", "TELKOM": ""})

    def test_provider_str_stays_bare_name(self):
        from .models import LinkProvider

        p, _ = LinkProvider.objects.update_or_create(name="ICON", defaults={"am_name": "AM Budi"})
        self.assertEqual(str(p), "ICON")


class FlipBaaNewLinkTest(TestCase):
    """C86/V92/V93/V94: monthly New Link -> Active Link flip."""

    def setUp(self):
        from io import StringIO

        from .models import BaaStatus, SiteChangeLog

        self.out = StringIO()
        self.active, _ = BaaStatus.objects.get_or_create(name="Active Link")
        self.new_link, _ = BaaStatus.objects.get_or_create(name="New Link")
        self.upgrade, _ = BaaStatus.objects.get_or_create(name="Upgrade Link")
        self.downgrade, _ = BaaStatus.objects.get_or_create(name="Downgrade Link")
        self.relokasi, _ = BaaStatus.objects.get_or_create(name="Relokasi")
        self.sites = {
            "new": Members.objects.create(name="N", member_id="N1", baa_status_category=self.new_link),
            "up": Members.objects.create(name="U", member_id="U1", baa_status_category=self.upgrade),
            "down": Members.objects.create(name="D", member_id="D1", baa_status_category=self.downgrade),
            "rel": Members.objects.create(name="R", member_id="R1", baa_status_category=self.relokasi),
            "null": Members.objects.create(name="X", member_id="X1", baa_status_category=None),
        }
        SiteChangeLog.objects.all().delete()

    def _run(self):
        from django.core.management import call_command

        call_command("flip_baa_new_link", stdout=self.out)

    def test_flips_only_new_link_rows_and_logs_one_auto_row_each(self):
        from .models import Members, SiteChangeLog

        self._run()
        for key in ("up", "down", "rel", "null"):
            self.sites[key].refresh_from_db()
        self.assertEqual(self.sites["up"].baa_status_category, self.upgrade)
        self.assertEqual(self.sites["down"].baa_status_category, self.downgrade)
        self.assertEqual(self.sites["rel"].baa_status_category, self.relokasi)
        self.assertIsNone(self.sites["null"].baa_status_category)
        self.sites["new"].refresh_from_db()
        self.assertEqual(self.sites["new"].baa_status_category, self.active)
        logs = list(SiteChangeLog.objects.all())
        self.assertEqual(len(logs), 1)
        row = logs[0]
        self.assertEqual(
            (row.member_id, row.field, row.old_value, row.new_value, row.action, row.user_id),
            (self.sites["new"].pk, "baa_status_category", "New Link", "Active Link", "auto", None),
        )
        self.assertIsNotNone(row.batch_id)
        # V92: no New Link survives the run.
        self.assertFalse(Members.objects.filter(baa_status_category__name="New Link").exists())

    def test_second_run_is_idempotent(self):
        from .models import SiteChangeLog

        self._run()
        self._run()
        self.assertEqual(SiteChangeLog.objects.count(), 1)

    def test_all_flipped_rows_share_one_batch_id(self):
        from .models import SiteChangeLog

        extra = Members.objects.create(name="N2", member_id="N2", baa_status_category=self.new_link)
        other = Members.objects.create(name="N3", member_id="N3", baa_status_category=self.new_link)
        self._run()
        rows = list(SiteChangeLog.objects.all())
        self.assertEqual(len(rows), 3)
        self.assertEqual(len({r.batch_id for r in rows}), 1)
        self.assertEqual({r.member_id for r in rows}, {self.sites["new"].pk, extra.pk, other.pk})

    def test_missing_lookup_exits_zero(self):
        from .models import BaaStatus, Members, SiteChangeLog

        BaaStatus.objects.filter(name="Active Link").delete()
        self._run()  # must not raise
        self.assertEqual(SiteChangeLog.objects.count(), 0)
        self.sites["new"].refresh_from_db()
        self.assertEqual(self.sites["new"].baa_status_category, self.new_link)

    def test_history_api_serves_auto_rows_for_filter(self):
        from rest_framework.test import APIClient

        boss = User.objects.create_superuser(username="flipboss", password="pass1234")
        self._run()
        client = APIClient()
        client.force_authenticate(user=boss)
        r = client.get("/api/members/sites/history/?action=auto")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["count"], 1)
        row = r.json()["results"][0]
        self.assertEqual((row["action"], row["field"], row["old_value"], row["new_value"], row["user"]),
                         ("auto", "baa_status_category", "New Link", "Active Link", None))
        self.assertEqual(row["site"], "N")


class DashboardPeriodAndBaaBreakdownTest(TestCase):
    """T99: `?period=` over online_at + `baa_breakdown`. Cites C88,C89,V96,V97."""

    def setUp(self):
        from rest_framework.test import APIClient

        from .models import BaaStatus

        self.api = APIClient()
        self.org = Organizations.objects.create(name="OrgPeriod")
        self.today = timezone.localdate()
        y, m = self.today.year, self.today.month
        from datetime import date

        # Boundaries: first day this month, last day this month, first day next month.
        self.month_start = date(y, m, 1)
        nxt_m = date(y + (m == 12), m % 12 + 1, 1)
        self.month_end = nxt_m - timedelta(days=1)
        self.next_month_start = nxt_m
        self.active, _ = BaaStatus.objects.get_or_create(name="Active Link")
        self.upgrade, _ = BaaStatus.objects.get_or_create(name="Upgrade Link")
        from networks.models import Networks

        self.net = Networks.objects.create(name="NetP", network_id="NPP")
        self.org.networks.add(self.net)
        # Org has sites spanning the windows + one NULL online_at.
        self.in_month = Members.objects.create(
            name="InMonth", member_id="P1", network=self.net,
            online_at=self.month_start, baa_status_category=self.active,
        )
        self.in_month_last = Members.objects.create(
            name="InMonthLast", member_id="P2", network=self.net,
            online_at=self.month_end, baa_status_category=self.upgrade,
        )
        self.next_month = Members.objects.create(
            name="NextMonth", member_id="P3", network=self.net,
            online_at=self.next_month_start, baa_status_category=self.active,
        )
        self.null_time = Members.objects.create(
            name="NullTime", member_id="P4", network=self.net,
            online_at=None, baa_status_category=None,
        )
        self.user = User.objects.create_user(
            username="perioduser", password="pass1234", organization=self.org
        )
        self.api.force_authenticate(self.user)

    def _stats(self, **params):
        r = self.api.get("/api/members/sites/stats/", params)
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_this_month_includes_first_and_last_day_excludes_next_first(self):
        # V96: half-open [start, next-start).
        stats = self._stats(period="this_month")
        self.assertEqual(stats["total_sites"], 2)
        stats = self._stats(period="this_month", status="all")
        self.assertEqual(stats["total_sites"], 2)

    def test_last_month_window_excludes_this_month(self):
        # A site starting on the 1st of this month is outside last month.
        stats = self._stats(period="last_month")
        self.assertEqual(stats["total_sites"], 0)

    def test_this_year_includes_all_non_null_in_year(self):
        from datetime import date

        expected = 2 + (1 if self.next_month_start.year == self.today.year else 0)
        stats = self._stats(period="this_year")
        self.assertEqual(stats["total_sites"], expected)

    def test_last_year_window(self):
        from datetime import date

        old = Members.objects.create(
            name="Old", member_id="P5", network=self.net,
            online_at=date(self.today.year - 1, 6, 15),
        )
        stats = self._stats(period="last_year")
        self.assertEqual(stats["total_sites"], 1)
        stats = self._stats()
        self.assertEqual(stats["total_sites"], 5)

    def test_null_online_at_never_matches_any_window(self):
        # V97: NULL online_at contributes only when period is absent.
        for p in ("this_month", "last_month", "this_year", "last_year"):
            stats = self._stats(period=p)
            self.assertLessEqual(stats["total_sites"], 3)  # P4 never counted
        self.assertEqual(self._stats(period="this_month")["total_sites"], 2)
        self.assertEqual(self._stats()["total_sites"], 4)

    def test_unknown_or_empty_period_is_all_time(self):
        # V97: unknown/empty period behaves exactly like absent.
        base = self._stats()
        for p in ("", "bogus", "all_time"):
            stats = self._stats(period=p)
            self.assertEqual(stats["total_sites"], base["total_sites"])
            self.assertEqual(stats["online_sites"], base["online_sites"])

    def test_baa_breakdown_sums_to_total_and_null_row_last(self):
        # C89/V99: rows partition total_sites; every BaaStatus (zero included) + NULL last.
        stats = self._stats()
        rows = stats["baa_breakdown"]
        self.assertEqual(sum(r["count"] for r in rows), stats["total_sites"])
        self.assertIsNone(rows[-1]["status"])
        self.assertEqual(rows[-1]["count"], 1)
        by = {r["status"]: r["count"] for r in rows}
        self.assertEqual(by.get("Active Link"), 2)
        self.assertEqual(by.get("Upgrade Link"), 1)
        from .models import BaaStatus

        for name in BaaStatus.objects.values_list("name", flat=True):
            self.assertIn(name, by)  # zero-count statuses still listed

    def test_period_baa_scope_is_all_group_sites_not_online_at(self):
        # C91/V99: the period narrows time, NOT the BAA card scope — every site
        # of the group-scoped qs is counted, whatever its online_at.
        stats = self._stats(period="this_month")
        rows = stats["baa_breakdown"]
        self.assertEqual(sum(r["count"] for r in rows), 4)  # all 4 org sites
        self.assertEqual(stats["total_sites"], 2)  # online_at window only
        by = {r["status"]: r["count"] for r in rows}
        self.assertEqual(by.get("Active Link"), 2)  # in_month + next_month
        self.assertEqual(by.get("Upgrade Link"), 1)  # in_month_last
        self.assertIsNone(rows[-1]["status"])
        self.assertEqual(rows[-1]["count"], 1)  # null_time

    def _log(self, member, old, new, when, action="update"):
        from .models import SiteChangeLog

        row = SiteChangeLog.objects.create(
            member=member, action=action, field="baa_status_category",
            old_value=old, new_value=new,
        )
        SiteChangeLog.objects.filter(pk=row.pk).update(created_at=when)
        return row

    def _in_month_dt(self, day=1, hour=12):
        from datetime import datetime as dt

        return timezone.make_aware(
            dt(self.month_start.year, self.month_start.month, day, hour)
        )

    def _baa(self, period=None):
        params = {"period": period} if period else {}
        stats = self._stats(**params)
        return {r["status"]: r["count"] for r in stats["baa_breakdown"]}, stats

    def test_period_baa_shows_post_change_state_inside_window(self):
        # C91: a flip INSIDE the window shows its post-change state (new_value).
        self._log(self.in_month, "New Link", "Upgrade Link", self._in_month_dt(hour=10))
        by, _ = self._baa("this_month")
        self.assertEqual(by["Upgrade Link"], 2)
        self.assertEqual(by["Active Link"], 1)  # next_month only

    def test_period_baa_latest_change_in_window_wins(self):
        # C91: full replay to next_start — latest new_value before window end.
        self._log(self.in_month, "New Link", "Active Link", self._in_month_dt(hour=9))
        self._log(self.in_month, "Active Link", "Relokasi", self._in_month_dt(hour=11))
        by, _ = self._baa("this_month")
        self.assertEqual(by["Relokasi"], 1)
        self.assertEqual(by["New Link"], 0)

    def test_period_baa_post_window_change_shows_old_value(self):
        # C91/V99: a change after next_start falls back to its old_value.
        from datetime import datetime as dt

        after = timezone.make_aware(
            dt(self.next_month_start.year, self.next_month_start.month,
               self.next_month_start.day, 12)
        )
        self._log(self.in_month, "New Link", "Active Link", after)
        by, _ = self._baa("this_month")
        self.assertEqual(by["New Link"], 1)  # in_month replayed as pre-change
        self.assertEqual(by["Active Link"], 1)  # next_month, no log
        self.assertEqual(by["Upgrade Link"], 1)  # in_month_last

    def test_period_baa_post_window_empty_old_value_joins_unset(self):
        # C91: empty old_value fallback joins the status:null row, sorted last.
        from datetime import datetime as dt

        after = timezone.make_aware(
            dt(self.next_month_start.year, self.next_month_start.month,
               self.next_month_start.day, 12)
        )
        self._log(self.in_month, "", "Active Link", after)
        by, stats = self._baa("this_month")
        self.assertIsNone(stats["baa_breakdown"][-1]["status"])
        self.assertEqual(by[None], 2)  # null_time + in_month fallback

    def test_period_baa_replays_log_before_window(self):
        # V99: logs before the window are replayed, not ignored.
        prev_month = self.month_start - timedelta(days=1)
        from datetime import datetime as dt

        before = timezone.make_aware(dt(prev_month.year, prev_month.month, 15, 12))
        self._log(self.in_month, "New Link", "Relokasi", before)
        by, _ = self._baa("this_month")
        self.assertEqual(by["Relokasi"], 1)  # in_month's state at window end
        self.assertEqual(by["Active Link"], 1)  # next_month, no log

    def test_period_baa_counts_site_outside_online_at_window(self):
        # C91/V99: a BAA change on a site with online_at in a later window
        # still shows under this_month (prod: SIAB9107 online_at 2023).
        self._log(self.next_month, "New Link", "Relokasi", self._in_month_dt())
        by, stats = self._baa("this_month")
        self.assertEqual(by["Relokasi"], 1)
        self.assertEqual(sum(by.values()), 4)  # group-scoped site count
        self.assertEqual(stats["total_sites"], 2)

    def test_baa_sum_equals_scope_site_count_in_both_modes(self):
        # V96/V99: all time sums to total_sites; period sums to the group-scoped
        # site count (4), not to the online_at-window total_sites (2).
        self._log(self.in_month, "New Link", "Active Link", self._in_month_dt())
        by, stats = self._baa("this_month")
        self.assertEqual(sum(by.values()), 4)
        self.assertEqual(stats["total_sites"], 2)
        all_by, all_stats = self._baa()
        self.assertEqual(sum(all_by.values()), all_stats["total_sites"])
        self.assertEqual(sum(all_by.values()), 4)

    def test_group_aggregates_unchanged_by_period(self):
        # C88/V96: picker list stays org-wide.
        base = self._stats()["group_aggregates"]
        stats = self._stats(period="this_month")
        self.assertEqual(stats["group_aggregates"], base)

    def test_top_networks_narrow_with_period(self):
        # V63/V96: top_networks follows qs.
        stats = self._stats(period="this_month")
        rows = {r["name"]: r["sites"] for r in stats["top_networks"]}
        # this_month holds both in-month sites; both sit on the same network.
        self.assertEqual(rows.get("NetP"), 2)


class NotificationsBellTest(TestCase):
    """C93/C94/V101/V102: header bell over SiteChangeLog."""

    def setUp(self):
        from django.contrib.auth.models import Group
        from rest_framework.test import APIClient

        from .changelog import log_changes
        from .models import SiteChangeLog

        self.api = APIClient()
        self.log_changes = log_changes
        self.SiteChangeLog = SiteChangeLog
        self.org_a = Organizations.objects.create(name="OrgA")
        self.org_b = Organizations.objects.create(name="OrgB")
        self.net_a = Networks.objects.create(name="NetA", network_id="NA")
        self.net_b = Networks.objects.create(name="NetB", network_id="NB")
        self.org_a.networks.add(self.net_a)
        self.org_b.networks.add(self.net_b)
        self.site_a = Members.objects.create(name="SiteA", member_id="A1", network=self.net_a)
        self.site_a2 = Members.objects.create(name="SiteA2", member_id="A2", network=self.net_a)
        self.site_b = Members.objects.create(name="SiteB", member_id="B1", network=self.net_b)
        self.staff = User.objects.create_user(username="staff", password="p", organization=self.org_a)
        self.staff.groups.add(Group.objects.get_or_create(name="Support")[0])
        self.other_org = User.objects.create_user(username="other", password="p", organization=self.org_b)
        self.other_org.groups.add(Group.objects.get_or_create(name="Sales")[0])
        self.external = User.objects.create_user(username="ext", password="p", organization=self.org_a)
        self.external.groups.add(Group.objects.get_or_create(name="External")[0])

    def _log(self, member, old, new, field="notes", action="update", batch_id=None):
        return self.log_changes(member, self.staff, action, {field: old}, batch_id=batch_id)

    def _get(self, user, **params):
        self.api.force_authenticate(user)
        return self.api.get("/api/members/sites/notifications/", params)

    def _seen(self, user):
        self.api.force_authenticate(user)
        return self.api.post("/api/members/sites/notifications/seen/")

    def test_one_item_per_save_batch_with_all_fields(self):
        # C94/V102: N changed fields in one save -> ONE item with N fields.
        self.log_changes(self.site_a, self.staff, "update", {"notes": "a", "ip_address": "1.1.1.1"})
        body = self._get(self.staff).json()
        self.assertEqual(len(body["items"]), 1)
        self.assertEqual(len(body["items"][0]["fields"]), 2)
        self.assertEqual(body["unread"], 1)

    def test_two_sites_two_items_newest_first(self):
        self._log(self.site_a, "x", "y")
        self._log(self.site_a2, "x", "y")
        body = self._get(self.staff).json()
        self.assertEqual([i["site_name"] for i in body["items"]], ["SiteA2", "SiteA"])
        self.assertEqual(body["unread"], 2)

    def test_external_and_other_org_are_fenced(self):
        # V101: External 403; another org's user sees none of our sites.
        self._log(self.site_a, "x", "y")
        self.assertEqual(self._get(self.external).status_code, 403)
        self.assertEqual(self._seen(self.external).status_code, 403)
        self.assertEqual(self._get(self.other_org).json()["items"], [])
        self.assertEqual(self._get(self.other_org).json()["unread"], 0)

    def test_watermark_clears_unread_and_new_change_raises_again(self):
        # V102: seen sets watermark; a later change raises unread to 1 only.
        self._log(self.site_a, "x", "y")
        self.assertEqual(self._get(self.staff).json()["unread"], 1)
        self.assertEqual(self._seen(self.staff).json(), {"unread": 0, "seen_id": self.SiteChangeLog.objects.last().id})
        body = self._get(self.staff).json()
        self.assertEqual(body["unread"], 0)
        self.assertEqual(len(body["items"]), 1)  # list still readable
        self._log(self.site_a2, "x", "y")
        body = self._get(self.staff).json()
        self.assertEqual(body["unread"], 1)
        self.assertEqual(body["items"][0]["site_name"], "SiteA2")

    def test_sync_like_rows_produce_no_notification(self):
        # V101: no SiteChangeLog rows => no items (hourly sync is unlogged).
        Members.objects.create(name="Synced", member_id="S1", network=self.net_a)
        body = self._get(self.staff).json()
        self.assertEqual(body["items"], [])
        self.assertEqual(body["unread"], 0)

    def test_clear_hides_list_and_new_change_reappears(self):
        # C95/V103: clear hides items up to the newest log id; badge stays 0;
        # a later change shows as the single new item.
        from django.contrib.auth.models import Group

        self._log(self.site_a, "x", "y")
        self.api.force_authenticate(self.staff)
        r = self.api.post("/api/members/sites/notifications/clear/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["unread"], 0)
        body = self._get(self.staff).json()
        self.assertEqual(body["items"], [])
        self.assertEqual(body["unread"], 1)  # watermark untouched: badge still shows
        self.assertEqual(self._seen(self.staff).json()["unread"], 0)
        self._log(self.site_a2, "x", "y")
        body = self._get(self.staff).json()
        self.assertEqual([i["site_name"] for i in body["items"]], ["SiteA2"])
        self.assertEqual(body["unread"], 1)

    def test_clear_is_internal_only(self):
        # V103: External gets 403 from clear/.
        self.api.force_authenticate(self.external)
        self.assertEqual(self.api.post("/api/members/sites/notifications/clear/").status_code, 403)

    def test_since_cursor_filters_items(self):
        self._log(self.site_a, "x", "y")
        first = self._get(self.staff).json()["items"][0]["id"]
        self._log(self.site_a2, "x", "y")
        body = self._get(self.staff, since=first).json()
        self.assertEqual([i["site_name"] for i in body["items"]], ["SiteA2"])
