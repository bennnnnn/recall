import { useCallback, useEffect, useMemo } from "react";
import { Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/contexts/AuthContext";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { MemoryHeaderMenu } from "@/features/memory/components/MemoryHeaderMenu";
import { useMemoryDocuments } from "@/features/memory/hooks/useMemoryDocuments";
import { usePageEdit } from "@/features/memory/hooks/usePageEdit";
import { documentTitle, parseMemoryDate } from "@/features/memory/model/memoryDocuments";
import { factDisplayText, MEMORY_TEXT_MAX_LENGTH } from "@/features/memory/model/memoryFacts";
import { memoryFailureKey } from "@/features/memory/model/memoryFailure";
import type { MemoryDocument } from "@/features/memory/types";
import { useAccountViewOwner } from "@/hooks/useAccountViewOwner";
import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";
import { formatDate } from "@/lib/datetime/format";
import { notifyDestructive } from "@/lib/haptics";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { SkeletonList } from "@/ui/feedback/SkeletonLoader";
import { StateView } from "@/ui/feedback/StateView";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";
import { useKeyboardHeight } from "@/ui/hooks/useKeyboardHeight";
import { confirmDialog } from "@/ui/overlay/dialogs";

export default function MemoryDocumentScreen() {
  const view = useAccountViewOwner();
  return <DocumentContent key={view.key} isCurrentView={view.isCurrent} />;
}

type Styles = ReturnType<typeof makeStyles>;
type PageEdit = ReturnType<typeof usePageEdit>;

function DocumentContent({ isCurrentView }: { isCurrentView: () => boolean }) {
  const { token } = useAuth();
  const { key } = useLocalSearchParams<{ key: string }>();
  const { t } = useTranslation();
  const theme = useTheme();
  const router = useRouter();
  const feedback = useActionFeedbackOptional();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const memory = useMemoryDocuments(token);
  const { load, readAt, deleteDocument, deleteFact, editFact, setFactMuted } = memory;
  const document = memory.documents.find((doc) => doc.key === key);
  const goBack = useCallback(() => router.back(), [router]);
  const edit = usePageEdit({ document, editFact, deleteFact, isCurrentView, feedback, t, onPageGone: goBack });
  // iOS scrolls a focused field above the keyboard itself; Android lifts nothing (edge to edge).
  const keyboardHeight = useKeyboardHeight(Platform.OS === "android" && edit.draft !== null);
  const unmute = useCallback(async (factId: string) => {
    const done = await setFactMuted(factId, false);
    if (!done.ok && isCurrentView()) reportRecoverableError(feedback, t(memoryFailureKey(done.failure, "memory.mute_failed")));
  }, [setFactMuted, isCurrentView, feedback, t]);

  // Opened from a link, the pages may not be loaded yet.
  const missing = !document;
  useEffect(() => {
    if (missing && isCurrentView()) void load();
  }, [missing, isCurrentView, load]);
  // The API back after an outage: the pages read again.
  useReconnectRefresh(() => void load(), { onScreen: isCurrentView, readAt });

  const title = document ? documentTitle(document, t) : "";

  const removeDocument = useCallback(() => {
    if (!document) return;
    void confirmDialog({
      title: t("memory.clear_page_title", { title }),
      message: t("memory.clear_page_body"),
      confirmLabel: t("memory.clear_page", { title }),
      destructive: true,
    }).then(async (ok) => {
      if (!ok) return;
      const done = await deleteDocument(document.key);
      if (!isCurrentView()) return;
      if (!done.ok) {
        reportRecoverableError(feedback, t(memoryFailureKey(done.failure, "memory.delete_failed")));
        return;
      }
      notifyDestructive();
      router.back();
    });
  }, [document, t, title, deleteDocument, isCurrentView, feedback, router]);

  if (!token) return null;
  if (!document) {
    return <MissingPage loading={memory.loading} error={memory.error} load={load} isCurrentView={isCurrentView} s={s} />;
  }

  return (
    <View style={s.root}>
      <MemoryHeaderMenu
        items={[
          // In edit, Edit again would throw away what was typed: Cancel and Save are the way out.
          ...(edit.draft ? [] : [{ key: "edit", label: t("memory.edit_fact"), icon: "pencil" as const, onPress: edit.start, testID: "memory-edit" }]),
          {
            key: "delete-page",
            label: t("memory.clear_page", { title }),
            icon: "trash",
            destructive: true,
            onPress: removeDocument,
            testID: "memory-document-delete",
          },
        ]}
      />
      <ScrollView
        style={s.scroll}
        contentContainerStyle={[s.content, keyboardHeight > 0 && { paddingBottom: Space.lg + keyboardHeight }]}
        keyboardShouldPersistTaps="handled"
        automaticallyAdjustKeyboardInsets
        testID="memory-document"
      >
        <PageHeading document={document} title={title} edit={edit} s={s} />
        {edit.draft ? (
          <FactFields document={document} edit={edit} s={s} />
        ) : (
          <FactList document={document} onUnmute={(id) => void unmute(id)} s={s} />
        )}
      </ScrollView>
    </View>
  );
}

function MissingPage({ loading, error, load, isCurrentView, s }: {
  loading: boolean;
  error: boolean;
  load: () => Promise<unknown>;
  isCurrentView: () => boolean;
  s: Styles;
}) {
  const { t } = useTranslation();
  const router = useRouter();
  if (loading) return <SkeletonList />;
  // A failed read is not a deleted page: say so and offer the read again.
  return (
    <View style={s.center}>
      {error ? (
        <StateView
          variant="error"
          title={t("common.error")}
          onRetry={() => { if (isCurrentView()) void load(); }}
          retryLabel={t("common.retry")}
        />
      ) : (
        <StateView
          variant="empty"
          icon="sparkles"
          title={t("memory.document_gone")}
          onRetry={() => router.back()}
          retryLabel={t("memory.back_to_memory")}
        />
      )}
    </View>
  );
}

/** The page's name and when it last changed; Edit, or Cancel and Save. */
function PageHeading({ document, title, edit, s }: { document: MemoryDocument; title: string; edit: PageEdit; s: Styles }) {
  const { t } = useTranslation();
  const updated = parseMemoryDate(document.updated_at);
  return (
    <View style={s.heading}>
      <View style={s.titleRow}>
        <Text style={s.title} accessibilityRole="header">{title}</Text>
        {edit.draft ? (
          <>
            <TextAction label={t("common.cancel")} onPress={edit.cancel} disabled={edit.saving} s={s} testID="memory-edit-cancel" />
            <TextAction label={t("common.save")} onPress={() => void edit.save()} disabled={edit.saving} strong s={s} testID="memory-edit-save" />
          </>
        ) : null}
      </View>
      {updated ? (
        <Text style={s.updated}>{t("memory.updated", { date: formatDate(updated, "monthDayYear") })}</Text>
      ) : null}
    </View>
  );
}

function TextAction({ label, onPress, disabled, strong, s, testID }: {
  label: string;
  onPress: () => void;
  disabled?: boolean;
  strong?: boolean;
  s: Styles;
  testID: string;
}) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      hitSlop={10}
      accessibilityRole="button"
      accessibilityState={{ disabled: Boolean(disabled) }}
      testID={testID}
    >
      <Text style={[s.action, strong && s.actionStrong, disabled && s.actionDisabled]}>{label}</Text>
    </Pressable>
  );
}

/** The page's facts. A muted one (the user's, or recheck's) says so and can be used again. */
function FactList({ document, onUnmute, s }: { document: MemoryDocument; onUnmute: (id: string) => void; s: Styles }) {
  const { t } = useTranslation();
  return (
    <View style={s.facts}>
      {document.facts.map((fact) => (
        <View key={fact.id} style={s.fact} testID={`memory-fact-${fact.id}`}>
          <Text style={s.bullet}>•</Text>
          <View style={s.factBody}>
            <Text style={[s.factText, fact.status === "muted" && s.factMuted]}>{factDisplayText(fact.text)}</Text>
            {fact.status === "muted" ? (
              <View style={s.mutedRow}>
                <Text style={s.factMeta}>{t("memory.muted_label")}</Text>
                <TextAction label={t("memory.unmute_fact")} onPress={() => onUnmute(fact.id)} s={s} testID={`memory-unmute-${fact.id}`} />
              </View>
            ) : null}
          </View>
        </View>
      ))}
    </View>
  );
}

/** The page in edit: a field per fact and a remove button beside it. */
function FactFields({ document, edit, s }: { document: MemoryDocument; edit: PageEdit; s: Styles }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const draft = edit.draft;
  if (!draft) return null;
  return (
    <View style={s.facts}>
      {document.facts.filter((fact) => !draft.removed.has(fact.id)).map((fact) => (
        <View key={fact.id} style={s.fieldRow}>
          <TextInput
            style={s.field}
            value={draft.texts[fact.id] ?? ""}
            onChangeText={(text) => edit.change(fact.id, text)}
            multiline
            maxLength={MEMORY_TEXT_MAX_LENGTH}
            editable={!edit.saving}
            accessibilityLabel={t("memory.edit_fact")}
            testID={`memory-field-${fact.id}`}
          />
          <Pressable
            onPress={() => edit.remove(fact.id)}
            disabled={edit.saving}
            hitSlop={8}
            style={s.removeButton}
            accessibilityRole="button"
            accessibilityLabel={t("common.delete")}
            testID={`memory-field-remove-${fact.id}`}
          >
            <Icon name="trash" size={IconSize.sm} color={theme.danger} />
          </Pressable>
        </View>
      ))}
    </View>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    center: {
      flex: 1,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: theme.bg,
    },
    root: { flex: 1, backgroundColor: theme.bg },
    scroll: { flex: 1 },
    content: { padding: Space.md, paddingBottom: Space.lg, gap: Space.lg },
    heading: { gap: Space.xxs },
    titleRow: { flexDirection: "row", alignItems: "center", gap: Space.md },
    title: { ...Type.title, color: theme.text, flex: 1 },
    action: { ...Type.body, color: theme.primary },
    actionStrong: { ...Weight.semibold },
    actionDisabled: { opacity: 0.4 },
    updated: { ...Type.caption, color: theme.textTertiary },
    facts: { gap: Space.sm },
    fact: { flexDirection: "row", gap: Space.xs },
    bullet: { ...Type.body, ...Weight.semibold, color: theme.textSecondary },
    factBody: { flex: 1, gap: Space.xxs },
    factText: { ...Type.body, color: theme.text },
    factMuted: { color: theme.textSecondary },
    factMeta: { ...Type.caption, color: theme.textSecondary },
    mutedRow: { flexDirection: "row", alignItems: "center", gap: Space.sm },
    fieldRow: { flexDirection: "row", alignItems: "center", gap: Space.sm },
    field: {
      ...Type.body,
      flex: 1,
      color: theme.text,
      backgroundColor: theme.surface,
      borderRadius: Radius.md,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: theme.border,
      paddingHorizontal: Space.sm,
      paddingVertical: Space.xs,
    },
    removeButton: { padding: Space.xxs },
  });
}
