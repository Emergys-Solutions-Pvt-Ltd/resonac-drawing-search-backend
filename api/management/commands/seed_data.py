from django.core.management.base import BaseCommand
from api.models import CustomUser, PermissionItem, RolePermission, Building, Equipment, DrawingDocument

class Command(BaseCommand):
    help = "Seeds initial database data for Resonac Drawing Search (Users, Permissions, Roles, Buildings, Equipments, Documents)"

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.NOTICE("Starting database seeding..."))

        # 1. Create Superuser / Admin
        admin_user, created = CustomUser.objects.get_or_create(
            username="admin",
            defaults={
                "email": "admin@resonac.com",
                "first_name": "System",
                "last_name": "Administrator",
                "role": "Admin",
                "status": "Active",
                "is_staff": True,
                "is_superuser": True,
                "avatar_color": "#8b5cf6",
                "last_active": "Just now",
            }
        )
        if created:
            admin_user.set_password("admin123")
            admin_user.save()
            self.stdout.write(self.style.SUCCESS("Created admin superuser: admin / admin123"))
        else:
            self.stdout.write("Superuser 'admin' already exists.")

        # 2. Permissions
        permissions_data = [
            { "key": "search", "name": "Search drawings", "description": "Search drawing documents by number, type, or title." },
            { "key": "view", "name": "View drawings", "description": "View full drawing details, version history, and previews." },
            { "key": "download", "name": "Download drawings", "description": "Download source files or PDFs for offline usage." },
            { "key": "manage_users", "name": "Manage Users", "description": "Add, modify roles, and change system access status for users." },
            { "key": "manage_metadata", "name": "Manage MetaData", "description": "Add, edit, or configure drawing building and equipment tags." }
        ]

        perm_objects = {}
        for p in permissions_data:
            perm_obj, _ = PermissionItem.objects.get_or_create(
                key=p["key"],
                defaults={"name": p["name"], "description": p["description"]}
            )
            perm_objects[p["key"]] = perm_obj
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(permissions_data)} permission items."))

        # 3. Role Permissions
        role_permissions_data = {
            "Admin": {
                "perms": ["search", "view", "download", "manage_users", "manage_metadata"],
                "desc": "Full access to view, download, manage users, and configure drawing metadata."
            },
            "Engineer": {
                "perms": ["search", "view", "download"],
                "desc": "Access to search, view details, and download drawing assets. No management rights."
            },
            "Viewer": {
                "perms": ["search", "view"],
                "desc": "Read-only access to search and view drawing details. Download disabled."
            }
        }

        for role_name, role_info in role_permissions_data.items():
            role_obj, _ = RolePermission.objects.get_or_create(
                role=role_name,
                defaults={"description": role_info["desc"]}
            )
            role_obj.permissions.set([perm_objects[k] for k in role_info["perms"] if k in perm_objects])
            role_obj.save()
        self.stdout.write(self.style.SUCCESS("Seeded role permissions mapping."))

        # 4. Users
        users_data = [
            { "username": "alice.smith", "name": "Alice Smith", "email": "alice.smith@resonac.com", "role": "Admin", "status": "Active", "avatarColor": "#8b5cf6" },
            { "username": "bob.johnson", "name": "Bob Johnson", "email": "bob.johnson@resonac.com", "role": "Engineer", "status": "Active", "avatarColor": "#0ea5e9" },
            { "username": "charlie.brown", "name": "Charlie Brown", "email": "charlie.brown@resonac.com", "role": "Viewer", "status": "Active", "avatarColor": "#64748b" },
            { "username": "diana.prince", "name": "Diana Prince", "email": "diana.prince@resonac.com", "role": "Engineer", "status": "Inactive", "avatarColor": "#0ea5e9" },
            { "username": "evan.wright", "name": "Evan Wright", "email": "evan.wright@resonac.com", "role": "Viewer", "status": "Active", "avatarColor": "#64748b" },
            { "username": "fiona.gallagher", "name": "Fiona Gallagher", "email": "fiona.g@resonac.com", "role": "Engineer", "status": "Active", "avatarColor": "#0ea5e9" }
        ]

        user_objects = {}
        for u in users_data:
            user_obj, u_created = CustomUser.objects.get_or_create(
                username=u["username"],
                defaults={
                    "email": u["email"],
                    "first_name": u["name"].split()[0],
                    "last_name": u["name"].split()[-1] if len(u["name"].split()) > 1 else "",
                    "role": u["role"],
                    "status": u["status"],
                    "avatar_color": u["avatarColor"],
                    "last_active": "Recently",
                }
            )
            if u_created:
                user_obj.set_password("password123")
                user_obj.save()
            user_objects[u["username"]] = user_obj
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(users_data)} test users."))

        # 5. Buildings & Equipments
        buildings_set = {"B-12", "B-01", "HQ-1", "B-05", "C-02", "Site-A", "B-18", "Condo-X"}
        equipment_set = {"EQ-044", "EQ-201", "EQ-551", "EQ-552", "EQ-009"}

        building_objects = {}
        for b_code in buildings_set:
            b_obj, _ = Building.objects.get_or_create(code=b_code, defaults={"name": f"Building {b_code}"})
            building_objects[b_code] = b_obj

        equipment_objects = {}
        for e_code in equipment_set:
            e_obj, _ = Equipment.objects.get_or_create(code=e_code, defaults={"name": f"Equipment {e_code}"})
            equipment_objects[e_code] = e_obj

        self.stdout.write(self.style.SUCCESS("Seeded buildings and equipment."))

        # 6. Documents
        files_data = [
            { "id": 1, "st": "A", "document": "DOC-101", "version": "v1.0", "user": "NJagtap", "building": "B-12", "drawing": "N/A", "title": "Nikhil Jagtap Resume", "sub1": "HR", "sub2": "Resume", "equipment": "N/A", "manufacturer": "Resonac HR", "discipline_code": "ADMIN", "cost_center": "1001", "wbs": "WBS-HR-01", "functional_location": "HQ-FL-01", "status": "Approved", "lastModified": "2026-06-20", "fileName": "Nikhil_Jagtap_Resume.pdf" },
            { "id": 2, "st": "A", "document": "DOC-102", "version": "v1.0", "user": "ANahar", "building": "B-12", "drawing": "N/A", "title": "Abhishek Nahar Resume", "sub1": "HR", "sub2": "Resume", "equipment": "N/A", "manufacturer": "Resonac HR", "discipline_code": "ADMIN", "cost_center": "1001", "wbs": "WBS-HR-02", "functional_location": "HQ-FL-01", "status": "Approved", "lastModified": "2026-06-21", "fileName": "Resume I Abhishek Nahar.pdf" },
            { "id": 3, "st": "A", "document": "DOC-103", "version": "v1.1", "user": "JDoe", "building": "B-01", "drawing": "N/A", "title": "SXR Static Calculations", "sub1": "Engineering", "sub2": "Static Analysis", "equipment": "EQ-044", "manufacturer": "Acme Corp", "discipline_code": "MECH", "cost_center": "50012", "wbs": "WBS-ENG-03", "functional_location": "LOC-REACTOR-1", "status": "Approved", "lastModified": "2026-06-22", "fileName": "SXR_Static_11_12_25.pdf" },
            { "id": 4, "st": "B", "document": "DOC-104", "version": "v2.0", "user": "MJohnson", "building": "HQ-1", "drawing": "N/A", "title": "ServiceNow Basics Training", "sub1": "IT", "sub2": "Training Manual", "equipment": "N/A", "manufacturer": "ServiceNow", "discipline_code": "IT", "cost_center": "2005", "wbs": "WBS-IT-04", "functional_location": "HQ-FL-02", "status": "Approved", "lastModified": "2026-06-18", "fileName": "ServiceNow BasicsRf.pdf" },
            { "id": 5, "st": "A", "document": "DOC-105", "version": "v1.0", "user": "ASmith", "building": "HQ-1", "drawing": "N/A", "title": "Zywave Symposium Tickets", "sub1": "Admin", "sub2": "Tickets", "equipment": "N/A", "manufacturer": "Zywave Inc", "discipline_code": "ADMIN", "cost_center": "1002", "wbs": "WBS-ADM-05", "functional_location": "HQ-FL-03", "status": "Approved", "lastModified": "2026-06-23", "fileName": "Ticket(s)_For_AI-Native_Engineering_Symposium_at_Zywave_2026.pdf" },
            { "id": 6, "st": "A", "document": "DWG-201", "version": "v2.4", "user": "RKumar", "building": "B-05", "drawing": "DWG-X92", "title": "Architectural - Scaling & Multileaders", "sub1": "Structure", "sub2": "Floor 1", "equipment": "N/A", "manufacturer": "Autodesk", "discipline_code": "ARCH", "cost_center": "50012", "wbs": "WBS-ARC-06", "functional_location": "LOC-B05-F1", "status": "Approved", "lastModified": "2026-06-19", "fileName": "architectural_-_annotation_scaling_and_multileaders.dwg" },
            { "id": 7, "st": "A", "document": "DWG-202", "version": "v3.0", "user": "RKumar", "building": "B-05", "drawing": "DWG-X93", "title": "Architectural Example - Imperial", "sub1": "Structure", "sub2": "General", "equipment": "N/A", "manufacturer": "Autodesk", "discipline_code": "ARCH", "cost_center": "50012", "wbs": "WBS-ARC-07", "functional_location": "LOC-B05-GEN", "status": "Approved", "lastModified": "2026-06-20", "fileName": "architectural_example-imperial.dwg" },
            { "id": 8, "st": "A", "document": "DWG-203", "version": "v1.2", "user": "PLee", "building": "C-02", "drawing": "DWG-Y11", "title": "Blocks and Tables - Metric", "sub1": "Layout", "sub2": "Details", "equipment": "EQ-201", "manufacturer": "Acme Corp", "discipline_code": "ELEC", "cost_center": "3004", "wbs": "WBS-ELE-08", "functional_location": "LOC-C02-GRID", "status": "Approved", "lastModified": "2026-06-21", "fileName": "blocks_and_tables_-_metric.dwg" },
            { "id": 9, "st": "A", "document": "DWG-204", "version": "v2.1", "user": "JSmith", "building": "Site-A", "drawing": "DWG-C10", "title": "Civil Example - Imperial", "sub1": "Civil", "sub2": "Landscaping", "equipment": "N/A", "manufacturer": "Caterpillar", "discipline_code": "CIVIL", "cost_center": "4001", "wbs": "WBS-CIV-09", "functional_location": "SITE-A-NORTH", "status": "Approved", "lastModified": "2026-06-22", "fileName": "civil_example-imperial.dwg" },
            { "id": 10, "st": "B", "document": "DWG-205", "version": "v1.0", "user": "TBrown", "building": "B-18", "drawing": "DWG-M02", "title": "Mechanical Example - Imperial", "sub1": "Mechanical", "sub2": "Piping", "equipment": "EQ-551", "manufacturer": "General Electric", "discipline_code": "MECH", "cost_center": "50012", "wbs": "WBS-MCH-10", "functional_location": "LOC-PIPE-B18", "status": "Draft", "lastModified": "2026-06-15", "fileName": "mechanical_example-imperial.dwg" },
            { "id": 11, "st": "A", "document": "DWG-206", "version": "v1.1", "user": "TBrown", "building": "B-18", "drawing": "DWG-M03", "title": "Plot Screening & Fill Patterns", "sub1": "Mechanical", "sub2": "Details", "equipment": "EQ-552", "manufacturer": "General Electric", "discipline_code": "MECH", "cost_center": "50012", "wbs": "WBS-MCH-11", "functional_location": "LOC-PIPE-B18", "status": "Approved", "lastModified": "2026-06-16", "fileName": "plot_screening_and_fill_patterns.dwg" },
            { "id": 12, "st": "A", "document": "DWG-207", "version": "v4.2", "user": "OWright", "building": "Condo-X", "drawing": "DWG-V01", "title": "Condominium with Skylight", "sub1": "Rendering", "sub2": "Visualization", "equipment": "N/A", "manufacturer": "Skylight Co", "discipline_code": "ARCH", "cost_center": "6009", "wbs": "WBS-CND-12", "functional_location": "LOC-CONDO-ROOF", "status": "Approved", "lastModified": "2026-06-22", "fileName": "visualization_-_condominium_with_skylight.dwg" },
            { "id": 13, "st": "A", "document": "DWG-208", "version": "v3.1", "user": "OWright", "building": "Condo-X", "drawing": "DWG-V02", "title": "Conference Room Layout", "sub1": "Rendering", "sub2": "Visualization", "equipment": "EQ-009", "manufacturer": "Herman Miller", "discipline_code": "INT", "cost_center": "6009", "wbs": "WBS-CND-13", "functional_location": "LOC-CONF-MAIN", "status": "Approved", "lastModified": "2026-06-23", "fileName": "visualization_-_conference_room.dwg" },
            { "id": 14, "st": "A", "document": "DWF-301", "version": "v1.0", "user": "PLee", "building": "C-02", "drawing": "DWF-B01", "title": "Blocks and Tables DWF", "sub1": "Layout", "sub2": "Summary", "equipment": "EQ-201", "manufacturer": "Acme Corp", "discipline_code": "ELEC", "cost_center": "3004", "wbs": "WBS-ELE-14", "functional_location": "LOC-C02-GRID", "status": "Approved", "lastModified": "2026-06-14", "fileName": "blocks_and_tables.dwf" }
        ]

        for f in files_data:
            doc_obj, _ = DrawingDocument.objects.update_or_create(
                id=f["id"],
                defaults={
                    "st": f["st"],
                    "document": f["document"],
                    "version": f["version"],
                    "user_name": f["user"],
                    "building_code": f["building"],
                    "building": building_objects.get(f["building"]),
                    "drawing": f["drawing"],
                    "title": f["title"],
                    "sub1": f["sub1"],
                    "sub2": f["sub2"],
                    "equipment_code": f["equipment"],
                    "equipment": equipment_objects.get(f["equipment"]),
                    "manufacturer": f.get("manufacturer", ""),
                    "discipline_code": f.get("discipline_code", ""),
                    "cost_center": f.get("cost_center", ""),
                    "wbs": f.get("wbs", ""),
                    "functional_location": f.get("functional_location", ""),
                    "keywords": f.get("keywords", "Piping, Layout, Mechanical, Electrical"),
                    "status": f["status"],
                    "file_name": f["fileName"],
                }
            )
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(files_data)} drawing documents."))
        self.stdout.write(self.style.SUCCESS("Database seeding completed successfully!"))
