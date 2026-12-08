import { useMemo, useRef, useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import { Redirect, useIsFocused, useRouter } from "expo-router";
import { useTranslation } from "react-i18next";

import { AuthScrollLayout } from "@/features/auth/components/AuthScrollLayout";
import { Button } from "@/ui/controls/Button";
import { useAuth } from "@/contexts/AuthContext";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { FeatureShowcase, MAX_FONT_SCALE } from "@/features/auth/components/landing/FeatureShowcase";
import { offerPlansAfterSignIn } from "@/features/billing/model/welcomePlans";
import { tap } from "@/lib/haptics";
import { Space } from "@/lib/theme/space";
import { BrandAccent } from "@/lib/theme/accentRuntime";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { reportRecoverableError } from "@/lib/reportRecoverableError";

/** The landing: what the app does, shown as it does it, before sign-in, in the brand's indigo.
 * The slides turn by themselves and with a swipe; one Get started button, the same on every
 * slide, goes on to sign-in (owner, 2026-12-06). */
export default function Onboarding() {
  return (
    <BrandAccent>
      <Landing />
    </BrandAccent>
  );
}

function Landing() {
  const { onboarded, completeOnboarding } = useAuth();
  const router = useRouter();
  const theme = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const feedback = useActionFeedbackOptional();
  const [finishing, setFinishing] = useState(false);
  const finishingRef = useRef(false);
  const [slide, setSlide] = useState(0);
  // Another screen over the landing (sign-in) stops the slides turning.
  const focused = useIsFocused();

  if (onboarded) return <Redirect href="/login" />;

  const gradientColors = [theme.primaryLight, theme.bg] as const;

  const finish = async () => {
    if (finishingRef.current) return;
    tap();
    finishingRef.current = true;
    setFinishing(true);
    try {
      // A first visit sees the plans once after it signs in; it can keep Free.
      await Promise.all([completeOnboarding(), offerPlansAfterSignIn()]);
      router.replace("/login");
    } catch {
      reportRecoverableError(feedback, t("onboarding.finish_failed"));
    } finally {
      finishingRef.current = false;
      setFinishing(false);
    }
  };

  return (
    <LinearGradient colors={gradientColors} style={s.root}>
      {/* Headline and slides stay together, centred: a tall screen or a tablet shows no gap. */}
      <AuthScrollLayout
        justify="center"
        footer={
          <Button
            title={t("onboarding.get_started")}
            onPress={() => void finish()}
            loading={finishing}
            loadingLabel={t("onboarding.get_started")}
            disabled={finishing}
            size="lg"
            style={s.cta}
          />
        }
      >
        {/* Balanced lines: no word left alone on the second (Android balances, iOS pushes out). */}
        <Text
          style={s.tagline}
          accessibilityRole="header"
          maxFontSizeMultiplier={MAX_FONT_SCALE}
          textBreakStrategy="balanced"
          lineBreakStrategyIOS="push-out"
        >
          {t("onboarding.headline")}
        </Text>

        <View style={s.showcase}>
          <FeatureShowcase index={slide} onIndexChange={setSlide} autoplay={focused} />
        </View>
      </AuthScrollLayout>
    </LinearGradient>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    root: { flex: 1 },
    tagline: {
      ...Type.title,
      ...Weight.semibold,
      color: theme.text,
      textAlign: "center",
      marginTop: Space.sm,
      paddingHorizontal: Space.sm,
    },
    showcase: { marginTop: Space.lg, marginBottom: Space.md },
    cta: { alignSelf: "stretch" },
  });
}
