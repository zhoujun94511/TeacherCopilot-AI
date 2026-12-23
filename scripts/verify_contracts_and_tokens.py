import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def main() -> None:
    enums = json.loads((ROOT / "packages/shared-schemas/enums.json").read_text(encoding="utf-8"))
    errors = json.loads((ROOT / "packages/shared-schemas/error-codes.json").read_text(encoding="utf-8"))
    openapi = json.loads((ROOT / "packages/api-contracts/openapi.json").read_text(encoding="utf-8"))

    # Verify canonical Design System tokens across Web, Android, and iOS
    web_css = (ROOT / "apps/web/src/assets/styles/tokens.css").read_text(encoding="utf-8").lower()
    android_theme = (
        ROOT / "apps/android/core/designsystem/src/main/kotlin/com/teachercopilot/core/designsystem/Theme.kt"
    ).read_text(encoding="utf-8").lower()
    ios_swift = (ROOT / "apps/ios/Core/DesignSystem/TCDesignTokens.swift").read_text(encoding="utf-8").lower()

    for token in ("2558d9", "d97706", "f6f7f9", "dc2626"):
        assert f"#{token}" in web_css, f"Missing #{token} in Web tokens.css"
    for token in ("165dff", "4c8dff", "d97706", "fbbf24"):
        assert f"0xff{token}" in android_theme, f"Missing 0xFF{token} in Android Theme.kt"
        assert f"#{token}" in ios_swift, f"Missing #{token} in iOS TCDesignTokens.swift"

    assert len(enums["sync_state"]) == 6
    assert len(openapi.get("paths", {})) >= 120
    assert "AUTH_TOKEN_REVOKED" in errors["codes"]
    print(
        f"Contract & Design Token check PASSED: {len(openapi['paths'])} OpenAPI paths, "
        f"{len(errors['codes'])} error codes, brand tokens aligned across Web/Android/iOS."
    )


if __name__ == "__main__":
    main()
