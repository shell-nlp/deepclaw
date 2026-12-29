'use client'

import { useEffect } from 'react'

import styles from '../ChatInterface.module.css'
import { ChatView } from './ChatView'
import { ScheduleManagementView } from './management/ScheduleManagementView'
import scheduleStyles from './management/Schedules.module.css'
import { ScheduleBell } from './shared/ScheduleBell'
import { AppSidebar } from './shared/AppSidebar'
import { AuthBootScreen } from './shared/AuthBootScreen'
import { ChannelManagementView } from './management/ChannelManagementView'
import { KnowledgeManagementView } from './management/KnowledgeManagementView'
import { FileKnowledgeView } from './management/FileKnowledgeView'
import { getRouteHash } from './utils'
import { McpManagementView } from './management/McpManagementView'
import { SkillManagementView } from './management/SkillManagementView'
import { RbacManagementView } from './management/RbacManagementView'
import { UserManagementView } from './management/UserManagementView'
import { useChatPageController } from './hooks/useChatPageController'
import { useRoleCatalog } from './hooks/useRoleCatalog'
import { DeviceManagementView } from './management/DeviceManagementView'
import { AgentConfigView } from './management/AgentConfigView'
import { ModelManagementView } from './management/ModelManagementView'
import { UsageOverviewView } from './management/UsageOverviewView'
import { ChatFeedbackView } from './management/ChatFeedbackView'
import { SystemLogView } from './management/SystemLogView'
import { SsoSettingsView } from './management/SsoSettingsView'
import { useOnlinePresence } from './hooks/useOnlinePresence'
import { useBrowserErrorLog } from './hooks/useBrowserErrorLog'

export default function ChatInterface() {
  const {
    deviceState,
    viewMode,
    channelPage,
    channelNavExpanded,
    systemNavExpanded,
    sidebarCollapsed,
    knowledgePage,
    messages,
    inputValue,
    setInputValue,
    draftImages,
    draftFiles,
    setDraftFiles,
    setDraftImages,
    chatModels,
    selectedModelId,
    setSelectedModelId,
    reasoningChoice,
    setReasoningChoice,
    sessionId,
    runtimeMode,
    onAgentConfigSaved,
    historySessions,
    historyExpanded,
    setHistoryExpanded,
    historyLoading,
    historyLoadingSessionId,
    historyError,
    status,
    isProcessing,
    runningThreadIds,
    internetSearch,
    setInternetSearch,
    knowledgeEnabled,
    selectedKnowledgeBaseIds,
    knowledgeBaseOptions,
    knowledgePickerOpen,
    loadingKnowledgeBaseOptions,
    showInterrupt,
    interruptData,
    toolCallDurations,
    authReady,
    actor,
    accountMenuOpen,
    setAccountMenuOpen,
    adminUsers,
    loadingAdminUsers,
    userAdminNotice,
    userAdminError,
    knowledgeBases,
    knowledgeBaseTotal,
    knowledgeBasePage,
    setKnowledgeBasePage,
    knowledgeBaseSearchInput,
    setKnowledgeBaseSearchInput,
    setKnowledgeBaseSearch,
    selectedKnowledgeBaseId,
    selectedKnowledgeBase,
    checkedKnowledgeBaseIds,
    documents,
    uploadTasks,
    documentTotal,
    documentPage,
    setDocumentPage,
    documentSearchInput,
    setDocumentSearchInput,
    setDocumentSearch,
    checkedDocumentIds,
    selectedDocumentDetail,
    documentChunkPage,
    setDocumentChunkPage,
    loadingDocumentDetail,
    knowledgeBaseName,
    setKnowledgeBaseName,
    knowledgeBaseDescription,
    setKnowledgeBaseDescription,
    showCreateKnowledgeBaseModal,
    setShowCreateKnowledgeBaseModal,
    mcpConfigDraft,
    setMcpConfigDraft,
    mcpEnabled,
    mcpLoading,
    mcpSaving,
    mcpNotice,
    mcpError,
    skills,
    loadingSkills,
    uploadingSkills,
    skillNotice,
    skillError,
    managementError,
    managementNotice,
    loadingDocuments,
    savingKnowledgeBase,
    uploadingDocuments,
    deletingBulk,
    chatContainerRef,
    textareaRef,
    uploadInputRef,
    skillUploadInputRef,
    currentAssistantMessageIdRef,
    actorCapabilities,
    currentUserId,
    mcpDraftParseResult,
    savedMcpParseResult,
    mcpConfigDirty,
    handleChatScroll,
    showScrollToBottom,
    jumpToChatBottom,
    clearChat,
    compactContext,
    requestJson,
    withAuthHeaders,
    handleRetryMessage,
    navigateTo,
    openHistorySession,
    deleteHistorySession,
    handleChannelsNavClick,
    handleSystemNavClick,
    toggleSidebar,
    navigateToKnowledgeView,
    loadAdminUsers,
    handleKnowledgePickerOpenChange,
    handleKnowledgeSelectionChange,
    handleKnowledgeEnabledChange,
    saveMcpConfig,
    saveMcpServer,
    formatMcpConfig,
    toggleMcpEnabled,
    toggleMcpServer,
    loadMcpExample,
    clearMcpConfig,
    handleLogout,
    openLoginPage,
    createAdminUser,
    updateAdminUserRole,
    updateAdminUserStatus,
    updateAdminUserProfile,
    deleteAdminUser,
    resetAdminUserPassword,
    openSkillUploadDialog,
    handleUploadSkill,
    deleteSkill,
    toggleSkill,
    openKnowledgeBaseLibrary,
    openDocumentDetail,
    createKnowledgeBase,
    updateKnowledgeBase,
    deleteKnowledgeBase,
    bulkDeleteKnowledgeBases,
    openUploadDialog,
    handleUploadFiles,
    retryUploadTask,
    deleteUploadTask,
    updateDocumentChunk,
    renameDocument,
    deleteDocument,
    bulkDeleteDocuments,
    sendMessage,
    regenerateMessage,
    handleKeyDown,
    askRecommendedQuestion,
    abortRequest,
    handleInterruptAction,
    handleAskUserResponse,
    toggleKnowledgeBaseChecked,
    toggleDocumentChecked,
    knowledgeBasePageTotal,
    documentPageTotal,
    documentChunkPageTotal,
    visibleChunkTotal,
    chatDisabled,
  } = useChatPageController()

  const route_forbidden =
    (viewMode === 'schedules' && !actorCapabilities.canViewSchedules) ||
    (viewMode === 'skills' && !actorCapabilities.canManageSkills) ||
    (viewMode === 'mcp' && !actorCapabilities.canManageMcp) ||
    (viewMode === 'agent-config' && !actorCapabilities.canManageAgentConfig) ||
    (viewMode === 'models' && !actorCapabilities.canViewModels) ||
    (viewMode === 'usage-overview' && !actorCapabilities.canViewUsageOverview) ||
    (viewMode === 'chat-feedback' && !actorCapabilities.canViewFeedback) ||
    (viewMode === 'system-logs' && !actorCapabilities.canViewLogs) ||
    (viewMode === 'sso-settings' && !actorCapabilities.canManageSso) ||
    (viewMode === 'knowledge' && knowledgePage === 'users' && !actorCapabilities.canManageUsers) ||
    (viewMode === 'knowledge' && knowledgePage === 'roles' && !actorCapabilities.canViewRoles)

  useEffect(() => {
    // 旧账号的管理员哈希不能带入新登录的普通用户会话。
    if (authReady && route_forbidden) navigateTo('chat', undefined, undefined, true)
  }, [authReady, navigateTo, route_forbidden])

  useOnlinePresence({
    user_id: currentUserId,
    enabled: !actor.isGuest && Boolean(currentUserId),
    with_auth_headers: withAuthHeaders,
  })
  useBrowserErrorLog(!actor.isGuest && Boolean(currentUserId), withAuthHeaders)
  const roleCatalog = useRoleCatalog(requestJson, actorCapabilities.canManageRoles)
  const scheduleBell = actorCapabilities.canViewSchedules && (
    <ScheduleBell key={actor.userId} requestJson={requestJson} withAuthHeaders={withAuthHeaders}
      canManage={actorCapabilities.canManageSchedules} />
  )

  if (!authReady) {
    return <AuthBootScreen />
  }

  return (
    <div className={styles.container}>
      <div
        className={`${styles.workspaceLayout} ${
          sidebarCollapsed ? styles.workspaceLayoutSidebarCollapsed : ''
        }`}
      >
        <AppSidebar
          sidebarCollapsed={sidebarCollapsed}
          onToggleSidebar={toggleSidebar}
          viewMode={viewMode}
          knowledgePage={knowledgePage}
          channelPage={channelPage}
          onNavigate={navigateTo}
          historyExpanded={historyExpanded}
          canViewChat={actorCapabilities.canViewChat}
          canUseChat={actorCapabilities.canUseChat}
          onToggleHistory={() => setHistoryExpanded((expanded) => !expanded)}
          historyLoading={historyLoading}
          historyError={historyError}
          historySessions={historySessions}
          sessionId={sessionId}
          historyLoadingSessionId={historyLoadingSessionId}
          runningThreadIds={runningThreadIds}
          onOpenHistorySession={openHistorySession}
          onDeleteHistorySession={deleteHistorySession}
          channelNavExpanded={channelNavExpanded}
          onChannelsNavClick={handleChannelsNavClick}
          systemNavExpanded={systemNavExpanded}
          onSystemNavClick={handleSystemNavClick}
          actor={actor}
          canManageUsers={actorCapabilities.canManageUsers}
          canManageRoles={actorCapabilities.canManageRoles}
          canManageMcp={actorCapabilities.canManageMcp}
          canManageAgentConfig={actorCapabilities.canManageAgentConfig}
          canViewUsageOverview={actorCapabilities.canViewUsageOverview}
          canViewFeedback={actorCapabilities.canViewFeedback}
          canViewLogs={actorCapabilities.canViewLogs}
          canManageSso={actorCapabilities.canManageSso}
          accountMenuOpen={accountMenuOpen}
          onAccountMenuOpenChange={setAccountMenuOpen}
          onLogout={handleLogout}
        />

        <main className={styles.mainContent}>
          {viewMode !== 'chat' && scheduleBell && <div className={scheduleStyles.toolbar}>{scheduleBell}</div>}
          {viewMode === 'knowledge' && knowledgePage !== 'users' && knowledgePage !== 'roles' && (
            <nav className={styles.knowledgeNavigation} aria-label="知识库类型">
              <a href={getRouteHash('knowledge', 'libraries')} aria-current={knowledgePage !== 'files' ? 'true' : undefined}>
                知识库
              </a>
              <a href={getRouteHash('knowledge', 'files')} aria-current={knowledgePage === 'files' ? 'true' : undefined}>
                文件知识库
              </a>
            </nav>
          )}
          {route_forbidden ? (<div className={styles.managementViewport}><p>当前账号无权访问该页面，正在返回工作台。</p></div>) : viewMode === 'chat' ? (
            <ChatView
              notifications={scheduleBell}
              devices={deviceState.available}
              selectedDeviceId={deviceState.selectedDeviceId}
              onDeviceChange={deviceState.setSelectedDeviceId}
              messages={messages}
              status={status}
              isProcessing={isProcessing}
              sessionId={sessionId}
              runtimeMode={runtimeMode}
              knowledgeEnabled={knowledgeEnabled}
              knowledgeBaseOptions={knowledgeBaseOptions}
              selectedKnowledgeBaseIds={selectedKnowledgeBaseIds}
              knowledgePickerOpen={knowledgePickerOpen}
              loadingKnowledgeBaseOptions={loadingKnowledgeBaseOptions}
              skills={skills}
              showInterrupt={showInterrupt}
              interruptData={interruptData}
              inputValue={inputValue}
              draftImages={draftImages}
              onDraftImagesChange={setDraftImages}
              draftFiles={draftFiles}
              onDraftFilesChange={setDraftFiles}
              fileDraftKey={`${actor.userId}/${sessionId}`}
              canAttachFiles={actorCapabilities.canReadChatFiles && actorCapabilities.canWriteChatFiles}
              canReadFiles={actorCapabilities.canReadChatFiles}
              requestJson={requestJson}
              withAuthHeaders={withAuthHeaders}
              chatModels={chatModels}
              selectedModelId={selectedModelId}
              onModelChange={setSelectedModelId}
              reasoningChoice={reasoningChoice}
              onReasoningChoiceChange={setReasoningChoice}
              chatDisabled={chatDisabled}
              canUseChat={actorCapabilities.canUseChat}
              internetSearch={internetSearch}
              currentAssistantMessageId={currentAssistantMessageIdRef.current}
              chatContainerRef={chatContainerRef}
              onChatScroll={handleChatScroll}
              showScrollToBottom={showScrollToBottom}
              onJumpToBottom={jumpToChatBottom}
              textareaRef={textareaRef}
              toolCallDurations={toolCallDurations}
              onClearChat={clearChat}
              onCompactContext={compactContext}
              onInterruptAction={handleInterruptAction}
              onAskUserResponse={handleAskUserResponse}
              onInputChange={setInputValue}
              onKeyDown={handleKeyDown}
              onKnowledgePickerOpenChange={handleKnowledgePickerOpenChange}
              onKnowledgeSelectionChange={handleKnowledgeSelectionChange}
              onKnowledgeEnabledChange={handleKnowledgeEnabledChange}
              onInternetSearchChange={setInternetSearch}
              onNavigateToKnowledge={() => navigateTo('knowledge', 'libraries')}
              onNavigateToFiles={() => navigateTo('knowledge', 'files')}
              onAbortRequest={abortRequest}
              onSendMessage={sendMessage}
              onRegenerateMessage={regenerateMessage}
              onRecommendedQuestion={askRecommendedQuestion}
              onRetryMessage={handleRetryMessage}
            />
          ) : viewMode === 'schedules' ? (
            <div className={styles.managementViewport}>
              <ScheduleManagementView key={actor.userId} requestJson={requestJson} withAuthHeaders={withAuthHeaders}
                isGuest={actor.isGuest} canView={actorCapabilities.canViewSchedules}
                canManage={actorCapabilities.canManageSchedules} onLogin={openLoginPage} />
            </div>
          ) : viewMode === 'devices' ? (
            <div className={styles.managementViewport}>
              <DeviceManagementView key={actor.userId} actor={actor} state={deviceState} requestJson={requestJson} onLogin={openLoginPage}/>
            </div>
          ) : viewMode === 'agent-config' ? (
            <div className={styles.managementViewport}>
              <AgentConfigView
                request_json={requestJson}
                can_manage={actorCapabilities.canManageAgentConfig}
                on_saved={onAgentConfigSaved}
              />
            </div>
          ) : viewMode === 'skills' ? (
            <div className={styles.managementViewport}>
              <SkillManagementView
                skills={skills}
                total={skills.length}
                uploadingSkills={uploadingSkills}
                loadingSkills={loadingSkills}
                skillNotice={skillNotice}
                skillError={skillError}
                canManageSkills={actorCapabilities.canManageSkills}
                canManageSharedSkills={actorCapabilities.canManageSharedSkills}
                disabledMessage=""
                uploadInputRef={skillUploadInputRef}
                onOpenUploadDialog={openSkillUploadDialog}
                onUploadSkills={handleUploadSkill}
                onDeleteSkill={deleteSkill}
                onToggleSkill={toggleSkill}
              />
            </div>
          ) : viewMode === 'mcp' ? (
            <div className={styles.managementViewport}>
              {actorCapabilities.canManageMcp ? <McpManagementView
                mcpEnabled={mcpEnabled}
                mcpConfigDraft={mcpConfigDraft}
                mcpConfigDirty={mcpConfigDirty}
                mcpNotice={mcpNotice}
                mcpError={mcpError}
                draftError={mcpDraftParseResult.error}
                loading={mcpLoading}
                saving={mcpSaving}
                savedServerCount={savedMcpParseResult.serverSummaries.length}
                savedServerSummaries={savedMcpParseResult.serverSummaries}
                savedConfig={savedMcpParseResult.config}
                requestJson={requestJson}
                onMcpConfigDraftChange={setMcpConfigDraft}
                onSaveMcpConfig={saveMcpConfig}
                onSaveMcpServer={saveMcpServer}
                onFormatMcpConfig={formatMcpConfig}
                onToggleMcpEnabled={toggleMcpEnabled}
                onToggleMcpServer={toggleMcpServer}
                onLoadMcpExample={loadMcpExample}
                onClearMcpConfig={clearMcpConfig}
              /> : <p>当前账号没有管理 MCP 的权限。</p>}
            </div>
          ) : viewMode === 'models' ? (
            <div className={styles.managementViewport}>
              <ModelManagementView actor={actor} requestJson={requestJson} canManage={actorCapabilities.canManageModels} />
            </div>
          ) : viewMode === 'channels' ? (
            <div className={styles.managementViewport}>
              <ChannelManagementView
                actor={actor}
                userId={currentUserId}
                channelPage={channelPage}
                requestJson={requestJson}
              />
            </div>
          ) : viewMode === 'usage-overview' ? (
            <div className={styles.managementViewport}>
              <UsageOverviewView
                request_json={requestJson}
                can_view_accounts={actorCapabilities.canViewAccountUsage}
              />
            </div>
          ) : viewMode === 'chat-feedback' ? (
            <div className={styles.managementViewport}>
              <ChatFeedbackView
                request_json={requestJson}
                can_manage={actorCapabilities.canManageFeedback}
              />
            </div>
          ) : viewMode === 'system-logs' ? (
            <div className={styles.managementViewport}>
              <SystemLogView request_json={requestJson} />
            </div>
          ) : viewMode === 'sso-settings' ? (
            <div className={styles.managementViewport}>
              <SsoSettingsView
                request_json={requestJson}
                can_manage={actorCapabilities.canManageSso}
              />
            </div>
          ) : knowledgePage === 'files' ? (
            <div className={styles.managementViewport}>
              <FileKnowledgeView key={actor.userId} isGuest={actor.isGuest} ownerId={actor.userId}
                canRead={actorCapabilities.canReadChatFiles}
                canWrite={actorCapabilities.canWriteChatFiles}
                requestJson={requestJson} withAuthHeaders={withAuthHeaders} onLogin={openLoginPage} />
            </div>
          ) : knowledgePage === 'users' ? (
            <div className={styles.managementViewport}>
              <UserManagementView
                actor={actor}
                users={adminUsers}
                loading={loadingAdminUsers}
                notice={userAdminNotice}
                error={userAdminError}
                onOpenAuth={openLoginPage}
                onLoadUsers={loadAdminUsers}
                requestJson={requestJson}
                canManageUsers={actorCapabilities.canManageUsers}
                onCreateUser={createAdminUser}
                onUpdateUserRole={updateAdminUserRole}
                onUpdateUserStatus={updateAdminUserStatus}
                onUpdateUserProfile={updateAdminUserProfile}
                onDeleteUser={deleteAdminUser}
                currentUserId={currentUserId}
                onResetUserPassword={resetAdminUserPassword}
              />
            </div>
          ) : knowledgePage === 'roles' ? (
            <div className={styles.managementViewport}>
              <RbacManagementView
                canView={actorCapabilities.canViewRoles}
                canManage={actorCapabilities.canManageRoles}
                catalog={roleCatalog.roles}
                permissionDefinitions={roleCatalog.permissions}
                loading={roleCatalog.loading}
                busy={roleCatalog.busy}
                notice={roleCatalog.notice}
                error={roleCatalog.error}
                onCreateRole={roleCatalog.createRole}
                onSaveRole={roleCatalog.saveRole}
                onDeleteRole={roleCatalog.deleteRole}
                onSavePermissions={roleCatalog.savePermissions}
              />
            </div>
          ) : (
            <div className={styles.managementViewport}>
              <KnowledgeManagementView
                knowledgePage={knowledgePage}
                managementNotice={managementNotice}
                managementError={managementError}
                writeDisabled={!actorCapabilities.canManageKnowledge}
                writeDisabledMessage=""
                knowledgeBaseTotal={knowledgeBaseTotal}
                visibleChunkTotal={visibleChunkTotal}
                knowledgeBases={knowledgeBases}
                selectedKnowledgeBaseId={selectedKnowledgeBaseId}
                selectedKnowledgeBase={selectedKnowledgeBase}
                checkedKnowledgeBaseIds={checkedKnowledgeBaseIds}
                knowledgeBaseSearchInput={knowledgeBaseSearchInput}
                knowledgeBasePage={knowledgeBasePage}
                knowledgeBasePageTotal={knowledgeBasePageTotal}
                documents={documents}
                uploadTasks={uploadTasks}
                documentTotal={documentTotal}
                documentPage={documentPage}
                documentPageTotal={documentPageTotal}
                documentSearchInput={documentSearchInput}
                checkedDocumentIds={checkedDocumentIds}
                selectedDocumentDetail={selectedDocumentDetail}
                documentChunkPage={documentChunkPage}
                documentChunkPageTotal={documentChunkPageTotal}
                knowledgeBaseName={knowledgeBaseName}
                knowledgeBaseDescription={knowledgeBaseDescription}
                showCreateKnowledgeBaseModal={showCreateKnowledgeBaseModal}
                savingKnowledgeBase={savingKnowledgeBase}
                uploadingDocuments={uploadingDocuments}
                deletingBulk={deletingBulk}
                loadingDocuments={loadingDocuments}
                loadingDocumentDetail={loadingDocumentDetail}
                uploadInputRef={uploadInputRef}
                onNavigateTo={navigateToKnowledgeView}
                onUpdateKnowledgeBase={updateKnowledgeBase}
                onDeleteKnowledgeBase={deleteKnowledgeBase}
                onOpenUploadDialog={openUploadDialog}
                onHandleUploadFiles={handleUploadFiles}
                onRetryUploadTask={retryUploadTask}
                onDeleteUploadTask={deleteUploadTask}
                onUpdateDocumentChunk={updateDocumentChunk}
                onDocumentSearchInputChange={setDocumentSearchInput}
                onDocumentPageChange={setDocumentPage}
                onDocumentSearchChange={setDocumentSearch}
                onBulkDeleteDocuments={bulkDeleteDocuments}
                onToggleDocumentChecked={toggleDocumentChecked}
                onOpenDocumentDetail={openDocumentDetail}
                onRenameDocument={renameDocument}
                onDeleteDocument={deleteDocument}
                onDocumentChunkPageChange={setDocumentChunkPage}
                onKnowledgeBaseSearchInputChange={setKnowledgeBaseSearchInput}
                onKnowledgeBasePageChange={setKnowledgeBasePage}
                onKnowledgeBaseSearchChange={setKnowledgeBaseSearch}
                onBulkDeleteKnowledgeBases={bulkDeleteKnowledgeBases}
                onShowCreateKnowledgeBaseModalChange={setShowCreateKnowledgeBaseModal}
                onToggleKnowledgeBaseChecked={toggleKnowledgeBaseChecked}
                onOpenKnowledgeBaseLibrary={openKnowledgeBaseLibrary}
                onKnowledgeBaseNameChange={setKnowledgeBaseName}
                onKnowledgeBaseDescriptionChange={setKnowledgeBaseDescription}
                onCreateKnowledgeBase={createKnowledgeBase}
              />
            </div>
          )}
        </main>
      </div>
    </div>
  )
}
