/** Every operations and quality query, with the pages that read each one.
 *
 *  These live together because they answer one question between them --
 *  is the platform healthy and is its data trustworthy -- and because
 *  they are read from four different pages. Keeping them in one place is
 *  what makes the enabled flags checkable: each call below names the
 *  pages that render its numbers, and a test fails if a page reads data
 *  from a query that does not run there.
 *
 *  React Query caches by key, so a panel extracted out of App can call
 *  this hook itself rather than being handed fifteen props, and both
 *  callers share one request.
 */
import { useCallback } from "react";
import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type {
  ArticleQualityAudit,
  AttackReviewQueue,
  BackupStatus,
  EntityLexiconCoverage,
  EntityQualityReport,
  IngestionSourceHealth,
  IntelligenceQA,
  LaunchChecklist,
  LiveOpsStatus,
  OpsFixQueue,
  SearchQuality,
  SourceConfigValidation,
  SourceReliability,
} from "./api";
import type { View } from "./views";

export function useOperationsData({
  role,
  view,
  staffAccess,
}: {
  role?: string;
  view: View;
  staffAccess: boolean;
}) {
  const adminPageDataEnabled = role === "admin" && view === "admin";
  // Fetch admin data for the pages that actually read it, which is not
  // always the page it was named after.
  const adminDataFor = useCallback(
    (...views: View[]) => role === "admin" && views.includes(view),
    [role, view],
  );

  const ingestionRuns = useQuery({
    queryKey: ["ingestion-runs"],
    queryFn: api.ingestionRuns,
    enabled: adminPageDataEnabled,
  });
  const schedulerStatus = useQuery({
    queryKey: ["scheduler-status"],
    queryFn: api.schedulerStatus,
    enabled:
      adminDataFor("admin", "clients", "demo", "overview"),
    refetchInterval: 60_000,
  });
  const liveOps = useQuery<LiveOpsStatus>({
    queryKey: ["live-ops"],
    queryFn: api.liveOps,
    enabled:
      adminDataFor("admin", "overview"),
    refetchInterval: 60_000,
  });
  const backups = useQuery<BackupStatus>({
    queryKey: ["backups"],
    queryFn: api.backups,
    enabled:
      adminDataFor("admin", "demo"),
  });
  const launchChecklist = useQuery<LaunchChecklist>({
    queryKey: ["launch-checklist"],
    queryFn: api.launchChecklist,
    enabled:
      adminDataFor("admin", "demo"),
    refetchInterval: 60_000,
  });
  const clientBriefReadiness = useQuery({
    queryKey: ["client-brief-readiness"],
    queryFn: api.clientBriefReadiness,
    // Also read by the admin page and the war room.
    enabled: staffAccess && ["clients", "admin", "demo"].includes(view),
  });
  const sourceHealth = useQuery<IngestionSourceHealth>({
    queryKey: ["source-health"],
    queryFn: api.sourceHealth,
    enabled:
      adminDataFor("admin", "clients", "demo", "overview"),
  });
  const sourceReliability = useQuery<SourceReliability>({
    queryKey: ["source-reliability"],
    queryFn: api.sourceReliability,
    enabled:
      adminDataFor("admin", "demo"),
  });
  const sourceConfigValidation = useQuery<SourceConfigValidation>({
    queryKey: ["source-config-validation"],
    queryFn: api.sourceConfigValidation,
    enabled: adminPageDataEnabled,
  });
  const articleQuality = useQuery<ArticleQualityAudit>({
    queryKey: ["article-quality"],
    queryFn: api.articleQuality,
    enabled:
      adminDataFor("admin", "clients", "demo", "overview"),
  });
  const intelligenceQA = useQuery<IntelligenceQA>({
    queryKey: ["intelligence-qa"],
    queryFn: api.intelligenceQA,
    enabled:
      adminDataFor("admin", "clients", "demo"),
  });
  const opsFixQueue = useQuery<OpsFixQueue>({
    queryKey: ["ops-fix-queue"],
    queryFn: api.opsFixQueue,
    enabled:
      adminDataFor("admin", "overview"),
  });
  const entityReviewQueue = useQuery({
    queryKey: ["entity-review"],
    queryFn: () => api.entityReviewQueue(),
    enabled: adminPageDataEnabled,
  });
  const entityQualityReport = useQuery<EntityQualityReport>({
    queryKey: ["entity-quality-report"],
    queryFn: api.entityQualityReport,
    enabled:
      adminDataFor("admin", "overview"),
  });
  const attackReviewQueue = useQuery<AttackReviewQueue>({
    queryKey: ["attack-review-queue"],
    queryFn: api.attackReviewQueue,
    enabled: adminPageDataEnabled,
  });
  const searchQuality = useQuery<SearchQuality>({
    queryKey: ["search-quality"],
    queryFn: api.searchQuality,
    enabled: adminPageDataEnabled,
  });
  const entityLexiconCoverage = useQuery<EntityLexiconCoverage>({
    queryKey: ["entity-lexicon-coverage"],
    queryFn: api.entityLexiconCoverage,
    enabled: adminPageDataEnabled,
  });

  const ingestionRunData = ingestionRuns.data ?? [];
  const schedulerStatusData = schedulerStatus.data;
  const liveOpsData = liveOps.data;
  const backupData = backups.data;
  const launchChecklistData = launchChecklist.data;
  const clientBriefReadinessData = clientBriefReadiness.data ?? [];
  const sourceHealthData = sourceHealth.data;
  const sourceReliabilityData = sourceReliability.data;
  const sourceConfigValidationData = sourceConfigValidation.data;
  const articleQualityData = articleQuality.data;
  const intelligenceQAData = intelligenceQA.data;
  const opsFixQueueData = opsFixQueue.data;
  const entityReviewData = entityReviewQueue.data ?? [];
  const entityQualityData = entityQualityReport.data;
  const attackReviewData = attackReviewQueue.data;
  const searchQualityData = searchQuality.data;
  const entityLexiconData = entityLexiconCoverage.data;

  return {
    adminPageDataEnabled,
    ingestionRunData,
    schedulerStatusData,
    liveOpsData,
    backupData,
    launchChecklistData,
    clientBriefReadinessData,
    sourceHealthData,
    sourceReliabilityData,
    sourceConfigValidationData,
    articleQualityData,
    intelligenceQAData,
    opsFixQueueData,
    entityReviewData,
    entityQualityData,
    attackReviewData,
    searchQualityData,
    entityLexiconData,
  };
}
