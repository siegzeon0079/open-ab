"""Clean-room tests for expanded FactoryTalk Optix project parsing."""

from __future__ import annotations

import io
import zipfile

from open_ab.exporters.html_dossier import export_html_dossier
from open_ab.parsers.hmi_optix import parse_optix_project


def test_optix_nested_zip_extracts_ui_model_retentivity_translations_and_netlogic() -> None:
    prefix = "OptixSample-main/"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            prefix + "SampleApp.optix",
            (
                "Project:\n"
                "  Name: SampleApp\n"
                "  ProductVersion: 1.4.2\n"
                "  Locales:\n"
                "    - en-US\n"
                "    - es-ES\n"
                "  Dependencies:\n"
                "    2:\n"
                "      Module: FTOptix.UI\n"
                "    3:\n"
                "      Module: FTOptix.NetLogic\n"
            ),
        )
        zf.writestr(
            prefix + "Nodes/UI/UI.yaml",
            (
                "Name: UI\n"
                "Type: UIFolder\n"
                "Children:\n"
                "- Name: MainWindow\n"
                "  Type: MainWindow\n"
                "  Children:\n"
                "  - Name: Width\n"
                "    Type: BaseDataVariableType\n"
                "    Value: 1280\n"
                "  - Name: Height\n"
                "    Type: BaseDataVariableType\n"
                "    Value: 720\n"
                "  - Name: StartBtn\n"
                "    Type: Button\n"
                "    Children:\n"
                "    - Name: LeftMargin\n"
                "      Value: 40\n"
                "    - Name: TopMargin\n"
                "      Value: 60\n"
                "    - Name: Text\n"
                "      Value: Start\n"
                "    - Name: DynamicLink\n"
                "      Value: /Objects/SampleApp/Model/RunCmd\n"
            ),
        )
        zf.writestr(
            prefix + "Nodes/Model/Model.yaml",
            (
                "Name: Model\n"
                "Type: ModelCategoryFolder\n"
                "Children:\n"
                "- Name: RunCmd\n"
                "  Type: BaseDataVariableType\n"
                "  DataType: Boolean\n"
                "  Value: false\n"
            ),
        )
        zf.writestr(
            prefix + "Nodes/Retentivity/Retentivity.yaml",
            (
                "Name: Retentivity\n"
                "Type: RetentivityStorage\n"
                "Children:\n"
                "- Name: SecurityRetentivity\n"
                "  Type: RetentivityStorage\n"
            ),
        )
        zf.writestr(
            prefix + "Nodes/Translations/Translations.yaml",
            (
                "Name: Translations\n"
                "Type: TranslationsCategoryFolder\n"
                "Children:\n"
                "- Name: LocalizationDictionary1\n"
                "  Type: LocalizationDictionary\n"
                "  Value: en-US,es-ES\n"
            ),
        )
        zf.writestr(
            prefix + "ProjectFiles/NetSolution/AppNetLogic.cs",
            (
                "public class AppNetLogic : BaseNetLogic\n"
                "{\n"
                "    public override void Start() { Log.Info(\"started\"); }\n"
                "}\n"
            ),
        )

    ir = parse_optix_project(buf.getvalue(), "SampleApp.zip")
    assert ir.controller.name == "SampleApp"
    assert ir.controller.software_version == "1.4.2"
    assert "FTOptix.UI" in ir.metadata["optix_modules"]
    assert "en-US" in ir.metadata["optix_locales"]
    assert "es-ES" in ir.metadata["optix_locales"]
    assert ir.metadata["optix_translation_count"] == 1

    # HMI screen & widget
    assert len(ir.hmi_screens) == 1
    assert ir.hmi_screens[0].name == "MainWindow"
    assert len(ir.hmi_screens[0].widgets) == 1
    assert ir.hmi_screens[0].widgets[0].name == "StartBtn"

    # Model & Retentivity tags
    tag_names = {t.name for t in ir.tags}
    assert "RunCmd" in tag_names
    assert "SecurityRetentivity" in tag_names

    # NetLogic C# routine
    routs = ir.all_routines()
    assert len(routs) == 1
    assert routs[0].name == "AppNetLogic"
    assert routs[0].program == "NetLogic"
    assert any("BaseNetLogic" in ln for ln in routs[0].st_lines)

    # HTML dossier renders cleanly with zero false OA004 callout
    doc = export_html_dossier(ir)
    assert 'class="oa004-callout"' not in doc
    assert "AppNetLogic" in doc
    assert "BaseNetLogic" in doc
    assert "MainWindow" in doc
    assert "RunCmd" in doc
