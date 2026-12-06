<!--
  Copyright (C) 2023 Nethesis S.r.l.
  Copyright (C) 2026 Genius Dynamics
  SPDX-License-Identifier: GPL-3.0-or-later
-->
<template>
  <cv-grid fullWidth>
    <cv-row>
      <cv-column class="page-title">
        <h2>{{ $t("status.title") }}</h2>
      </cv-column>
    </cv-row>
    <cv-row v-if="error.getStatus">
      <cv-column>
        <NsInlineNotification
          kind="error"
          :title="$t('action.get-status')"
          :description="error.getStatus"
          :showCloseButton="false"
        />
      </cv-column>
    </cv-row>
    <cv-row v-if="error.listBackupRepositories">
      <cv-column>
        <NsInlineNotification
          kind="error"
          :title="$t('action.list-backup-repositories')"
          :description="error.listBackupRepositories"
          :showCloseButton="false"
        />
      </cv-column>
    </cv-row>
    <cv-row v-if="error.listBackups">
      <cv-column>
        <NsInlineNotification
          kind="error"
          :title="$t('action.list-backups')"
          :description="error.listBackups"
          :showCloseButton="false"
        />
      </cv-column>
    </cv-row>
    <cv-row>
      <cv-column :md="4" :max="4">
        <NsInfoCard
          light
          :title="serverTitle"
          :description="serverDescription"
          :icon="Router32"
          :loading="loading.getServerStatus"
          :isErrorShown="!!error.getServerStatus"
          :errorTitle="$t('action.get-server-status')"
          :errorDescription="error.getServerStatus"
          class="min-height-card"
        >
          <template slot="content">
            <NsButton
              v-if="!server.configured && !loading.getServerStatus"
              kind="ghost"
              :icon="ArrowRight20"
              @click="goToAppPage(instanceName, 'settings')"
            >
              {{ $t("status.configure") }}
            </NsButton>
            <div v-else-if="server.running" class="card-rows">
              <div>
                {{ $t("status.version") }}:
                <strong>{{ server.version }}</strong>
              </div>
              <div>
                {{ $t("status.uptime") }}: <strong>{{ server.uptime }}</strong>
              </div>
              <div>
                {{ $t("status.connections") }}:
                <strong>{{ server.connections }}</strong>
              </div>
            </div>
          </template>
        </NsInfoCard>
      </cv-column>
      <cv-column :md="4" :max="4">
        <NsInfoCard
          light
          :title="String(server.jetstream.messages)"
          :description="$t('status.jetstream_messages')"
          :icon="DataBase32"
          :loading="loading.getServerStatus"
          class="min-height-card"
        >
          <template slot="content">
            <div v-if="server.running" class="card-rows">
              <div>
                {{ $t("status.streams_count") }}:
                <strong>{{ server.jetstream.streams }}</strong>
              </div>
              <div>
                {{ $t("status.consumers_count") }}:
                <strong>{{ server.jetstream.consumers }}</strong>
              </div>
              <div>
                {{ $t("status.storage") }}:
                <strong>{{ server.jetstream.bytes | byteFormat }}</strong>
              </div>
            </div>
          </template>
        </NsInfoCard>
      </cv-column>
      <cv-column :md="4" :max="4">
        <NsInfoCard
          light
          :title="$t('status.dashboard')"
          :description="
            server.dashboard_url
              ? server.dashboard_url
              : $t('status.dashboard_disabled')
          "
          :icon="Dashboard32"
          :loading="loading.getServerStatus"
          class="min-height-card"
        >
          <template slot="content">
            <NsButton
              v-if="server.dashboard_url"
              kind="ghost"
              :icon="Launch20"
              @click="goToDashboard"
            >
              {{ $t("status.open_dashboard") }}
            </NsButton>
            <NsButton
              v-else
              kind="ghost"
              :icon="ArrowRight20"
              @click="goToAppPage(instanceName, 'settings')"
            >
              {{ $t("status.configure") }}
            </NsButton>
          </template>
        </NsInfoCard>
      </cv-column>
      <cv-column :md="4" :max="4">
        <NsInfoCard
          light
          :title="status.instance || '-'"
          :description="$t('status.app_instance')"
          :icon="Application32"
          :loading="loading.getStatus"
          class="min-height-card"
        />
      </cv-column>
      <cv-column :md="4" :max="4">
        <NsInfoCard
          light
          :title="installationNodeTitle"
          :titleTooltip="installationNodeTitleTooltip"
          :description="$t('status.installation_node')"
          :icon="Chip32"
          :loading="loading.getStatus"
          class="min-height-card"
        />
      </cv-column>
      <cv-column :md="4" :max="4">
        <NsBackupCard
          :title="core.$t('backup.title')"
          :noBackupMessage="core.$t('backup.no_backup_configured')"
          :goToBackupLabel="core.$t('backup.go_to_backup')"
          :repositoryLabel="core.$t('backup.repository')"
          :statusLabel="core.$t('common.status')"
          :statusSuccessLabel="core.$t('common.success')"
          :statusNotRunLabel="core.$t('backup.backup_has_not_run_yet')"
          :statusErrorLabel="core.$t('error.error')"
          :completedLabel="core.$t('backup.completed')"
          :durationLabel="core.$t('backup.duration')"
          :totalSizeLabel="core.$t('backup.total_size')"
          :totalFileCountLabel="core.$t('backup.total_file_count')"
          :backupDisabledLabel="core.$t('common.disabled')"
          :showMoreLabel="core.$t('common.show_more')"
          :moduleId="instanceName"
          :moduleUiName="instanceLabel"
          :repositories="backupRepositories"
          :backups="backups"
          :loading="loading.listBackupRepositories || loading.listBackups"
          :coreContext="core"
          light
        />
      </cv-column>
      <cv-column :md="4" :max="4">
        <NsSystemLogsCard
          :title="core.$t('system_logs.card_title')"
          :description="
            core.$t('system_logs.card_description', {
              name: instanceLabel || instanceName,
            })
          "
          :buttonLabel="core.$t('system_logs.card_button_label')"
          :router="core.$router"
          context="module"
          :moduleId="instanceName"
          light
        />
      </cv-column>
    </cv-row>
    <!-- streams -->
    <cv-row>
      <cv-column class="page-subtitle">
        <h4>{{ $tc("status.streams", 2) }}</h4>
      </cv-column>
    </cv-row>
    <cv-row>
      <cv-column>
        <cv-tile light>
          <div v-if="!loading.getServerStatus">
            <NsEmptyState
              v-if="!server.streams.length"
              :title="$t('status.no_streams')"
            >
            </NsEmptyState>
            <cv-structured-list v-else>
              <template slot="headings">
                <cv-structured-list-heading>{{
                  $t("status.name")
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $t("status.subjects")
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $t("status.owner")
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $t("status.messages")
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $t("status.size")
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $t("status.max_age")
                }}</cv-structured-list-heading>
              </template>
              <template slot="items">
                <cv-structured-list-item
                  v-for="stream in server.streams"
                  :key="stream.name"
                >
                  <cv-structured-list-data class="break-word">{{
                    stream.name
                  }}</cv-structured-list-data>
                  <cv-structured-list-data class="break-word">{{
                    stream.subjects.join(", ")
                  }}</cv-structured-list-data>
                  <cv-structured-list-data>{{
                    stream.owner || "-"
                  }}</cv-structured-list-data>
                  <cv-structured-list-data>{{
                    stream.messages
                  }}</cv-structured-list-data>
                  <cv-structured-list-data>{{
                    stream.bytes | byteFormat
                  }}</cv-structured-list-data>
                  <cv-structured-list-data>{{
                    $tc("status.hours", stream.max_age_hours, {
                      count: stream.max_age_hours,
                    })
                  }}</cv-structured-list-data>
                </cv-structured-list-item>
              </template>
            </cv-structured-list>
          </div>
          <cv-skeleton-text
            v-else
            :paragraph="true"
            :line-count="4"
          ></cv-skeleton-text>
        </cv-tile>
      </cv-column>
    </cv-row>
    <!-- clients -->
    <cv-row>
      <cv-column class="page-subtitle">
        <h4>{{ $tc("status.clients", 2) }}</h4>
      </cv-column>
    </cv-row>
    <cv-row v-if="error.listClients">
      <cv-column>
        <NsInlineNotification
          kind="error"
          :title="$t('action.list-clients')"
          :description="error.listClients"
          :showCloseButton="false"
        />
      </cv-column>
    </cv-row>
    <cv-row>
      <cv-column>
        <cv-tile light>
          <div v-if="!loading.listClients">
            <NsEmptyState
              v-if="!clients.length"
              :title="$t('status.no_clients')"
            >
              <template #description>
                {{ $t("status.no_clients_description") }}
              </template>
            </NsEmptyState>
            <cv-structured-list v-else>
              <template slot="headings">
                <cv-structured-list-heading>{{
                  $t("status.client")
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $t("status.publish")
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $t("status.subscribe")
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $tc("status.streams", 1)
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $t("status.granted")
                }}</cv-structured-list-heading>
              </template>
              <template slot="items">
                <cv-structured-list-item
                  v-for="client in clients"
                  :key="client.client_id"
                >
                  <cv-structured-list-data>{{
                    client.client_id
                  }}</cv-structured-list-data>
                  <cv-structured-list-data class="break-word">{{
                    client.publish.join(", ") || "-"
                  }}</cv-structured-list-data>
                  <cv-structured-list-data class="break-word">{{
                    client.subscribe.join(", ")
                  }}</cv-structured-list-data>
                  <cv-structured-list-data>
                    {{ client.stream || "-" }}
                    <cv-tag
                      v-if="client.consumer"
                      kind="blue"
                      :label="$t('status.consumer')"
                      size="sm"
                    />
                  </cv-structured-list-data>
                  <cv-structured-list-data>{{
                    client.updated || "-"
                  }}</cv-structured-list-data>
                </cv-structured-list-item>
              </template>
            </cv-structured-list>
          </div>
          <cv-skeleton-text
            v-else
            :paragraph="true"
            :line-count="4"
          ></cv-skeleton-text>
        </cv-tile>
      </cv-column>
    </cv-row>
    <!-- services -->
    <cv-row>
      <cv-column class="page-subtitle">
        <h4>{{ $tc("status.services", 2) }}</h4>
      </cv-column>
    </cv-row>
    <cv-row v-if="!loading.getStatus">
      <cv-column v-if="!status.services.length">
        <cv-tile light>
          <NsEmptyState :title="$t('status.no_services')"> </NsEmptyState>
        </cv-tile>
      </cv-column>
      <cv-column
        v-else
        v-for="(service, index) in status.services"
        :key="index"
        :md="4"
        :max="4"
      >
        <NsSystemdServiceCard
          light
          class="min-height-card"
          :serviceName="service.name"
          :active="service.active"
          :failed="service.failed"
          :enabled="service.enabled"
          :icon="Cube32"
        />
      </cv-column>
    </cv-row>
    <cv-row v-else>
      <cv-column :md="4" :max="4">
        <cv-tile light>
          <cv-skeleton-text
            :paragraph="true"
            :line-count="4"
          ></cv-skeleton-text>
        </cv-tile>
      </cv-column>
    </cv-row>
    <!-- images -->
    <cv-row>
      <cv-column class="page-subtitle">
        <h4>{{ $tc("status.app_images", 2) }}</h4>
      </cv-column>
    </cv-row>
    <cv-row>
      <cv-column>
        <cv-tile light>
          <div v-if="!loading.getStatus">
            <NsEmptyState
              v-if="!status.images.length"
              :title="$t('status.no_images')"
            >
            </NsEmptyState>
            <cv-structured-list v-else>
              <template slot="headings">
                <cv-structured-list-heading>{{
                  $t("status.name")
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $t("status.size")
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $t("status.created")
                }}</cv-structured-list-heading>
              </template>
              <template slot="items">
                <cv-structured-list-item
                  v-for="(image, index) in status.images"
                  :key="index"
                >
                  <cv-structured-list-data class="break-word">{{
                    image.name
                  }}</cv-structured-list-data>
                  <cv-structured-list-data>{{
                    image.size
                  }}</cv-structured-list-data>
                  <cv-structured-list-data class="break-word">{{
                    image.created
                  }}</cv-structured-list-data>
                </cv-structured-list-item>
              </template>
            </cv-structured-list>
          </div>
          <cv-skeleton-text
            v-else
            :paragraph="true"
            :line-count="5"
          ></cv-skeleton-text>
        </cv-tile>
      </cv-column>
    </cv-row>
    <!-- volumes -->
    <cv-row>
      <cv-column class="page-subtitle">
        <h4>{{ $tc("status.app_volumes", 2) }}</h4>
      </cv-column>
    </cv-row>
    <cv-row>
      <cv-column>
        <cv-tile light>
          <div v-if="!loading.getStatus">
            <NsEmptyState
              v-if="!status.volumes.length"
              :title="$t('status.no_volumes')"
            >
            </NsEmptyState>
            <cv-structured-list v-else>
              <template slot="headings">
                <cv-structured-list-heading>{{
                  $t("status.name")
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $t("status.mount")
                }}</cv-structured-list-heading>
                <cv-structured-list-heading>{{
                  $t("status.created")
                }}</cv-structured-list-heading>
              </template>
              <template slot="items">
                <cv-structured-list-item
                  v-for="(volume, index) in status.volumes"
                  :key="index"
                >
                  <cv-structured-list-data>{{
                    volume.name
                  }}</cv-structured-list-data>
                  <cv-structured-list-data class="break-word">{{
                    volume.mount
                  }}</cv-structured-list-data>
                  <cv-structured-list-data>{{
                    volume.created
                  }}</cv-structured-list-data>
                </cv-structured-list-item>
              </template>
            </cv-structured-list>
          </div>
          <cv-skeleton-text
            v-else
            :paragraph="true"
            :line-count="5"
          ></cv-skeleton-text>
        </cv-tile>
      </cv-column>
    </cv-row>
  </cv-grid>
</template>

<script>
import to from "await-to-js";
import { mapState } from "vuex";
import {
  QueryParamService,
  TaskService,
  IconService,
  UtilService,
  PageTitleService,
} from "@nethserver/ns8-ui-lib";
import Dashboard32 from "@carbon/icons-vue/es/dashboard/32";

export default {
  name: "Status",
  mixins: [
    TaskService,
    QueryParamService,
    IconService,
    UtilService,
    PageTitleService,
  ],
  pageTitle() {
    return this.$t("status.title") + " - " + this.appName;
  },
  data() {
    return {
      q: {
        page: "status",
      },
      Dashboard32,
      urlCheckInterval: null,
      isRedirectChecked: false,
      redirectTimeout: 0,
      server: {
        configured: true,
        running: false,
        url: "",
        dashboard_url: "",
        version: "",
        uptime: "",
        connections: 0,
        jetstream: { streams: 0, consumers: 0, messages: 0, bytes: 0 },
        streams: [],
      },
      clients: [],
      status: {
        instance: "",
        services: [],
        images: [],
        volumes: [],
      },
      backupRepositories: [],
      backups: [],
      loading: {
        getStatus: false,
        listBackupRepositories: false,
        listBackups: false,
        getServerStatus: false,
        listClients: false,
      },
      error: {
        getStatus: "",
        listBackupRepositories: "",
        listBackups: "",
        getServerStatus: "",
        listClients: "",
      },
    };
  },
  computed: {
    ...mapState(["instanceName", "instanceLabel", "core", "appName"]),
    serverTitle() {
      if (!this.server.configured) {
        return this.$t("status.not_configured");
      }
      return this.server.running
        ? this.$t("status.running")
        : this.$t("status.not_running");
    },
    serverDescription() {
      return this.server.url || this.$t("status.nats_server");
    },
    installationNodeTitle() {
      if (this.status && this.status.node) {
        if (this.status.node_ui_name) {
          return this.status.node_ui_name;
        } else {
          return this.$t("status.node") + " " + this.status.node;
        }
      } else {
        return "-";
      }
    },
    installationNodeTitleTooltip() {
      if (this.status && this.status.node_ui_name) {
        return this.$t("status.node") + " " + this.status.node;
      } else {
        return "";
      }
    },
  },
  beforeRouteEnter(to, from, next) {
    next((vm) => {
      vm.watchQueryData(vm);
      vm.urlCheckInterval = vm.initUrlBindingForApp(vm, vm.q.page);
    });
  },
  beforeRouteLeave(to, from, next) {
    clearInterval(this.urlCheckInterval);
    next();
  },
  mounted() {
    this.redirectTimeout = setTimeout(
      () => (this.isRedirectChecked = true),
      200
    );
  },
  beforeUnmount() {
    clearTimeout(this.redirectTimeout);
  },
  created() {
    this.getServerStatus();
    this.listClients();
    this.getStatus();
    this.listBackupRepositories();
  },
  methods: {
    goToDashboard() {
      window.open(this.server.dashboard_url, "_blank");
    },
    runReaderTask(taskAction, loadingKey, onCompleted) {
      this.loading[loadingKey] = true;
      this.error[loadingKey] = "";
      const eventId = this.getUuid();
      this.core.$root.$once(
        `${taskAction}-aborted-${eventId}`,
        (taskResult, taskContext) => {
          console.error(`${taskContext.action} aborted`, taskResult);
          this.error[loadingKey] = this.$t("error.generic_error");
          this.loading[loadingKey] = false;
        }
      );
      this.core.$root.$once(
        `${taskAction}-completed-${eventId}`,
        (taskContext, taskResult) => {
          onCompleted(taskResult.output);
          this.loading[loadingKey] = false;
        }
      );
      return to(
        this.createModuleTaskForApp(this.instanceName, {
          action: taskAction,
          extra: {
            title: this.$t("action." + taskAction),
            isNotificationHidden: true,
            eventId,
          },
        })
      ).then((res) => {
        if (res[0]) {
          console.error(`error creating task ${taskAction}`, res[0]);
          this.error[loadingKey] = this.getErrorMessage(res[0]);
          this.loading[loadingKey] = false;
        }
      });
    },
    getServerStatus() {
      return this.runReaderTask(
        "get-server-status",
        "getServerStatus",
        (output) => {
          this.server = output;
        }
      );
    },
    listClients() {
      return this.runReaderTask("list-clients", "listClients", (output) => {
        this.clients = output.clients;
      });
    },
    async getStatus() {
      this.loading.getStatus = true;
      this.error.getStatus = "";
      const taskAction = "get-status";
      const eventId = this.getUuid();

      // register to task error
      this.core.$root.$once(
        `${taskAction}-aborted-${eventId}`,
        this.getStatusAborted
      );

      // register to task completion
      this.core.$root.$once(
        `${taskAction}-completed-${eventId}`,
        this.getStatusCompleted
      );

      const res = await to(
        this.createModuleTaskForApp(this.instanceName, {
          action: taskAction,
          extra: {
            title: this.$t("action." + taskAction),
            isNotificationHidden: true,
            eventId,
          },
        })
      );
      const err = res[0];

      if (err) {
        console.error(`error creating task ${taskAction}`, err);
        this.error.getStatus = this.getErrorMessage(err);
        this.loading.getStatus = false;
        return;
      }
    },
    getStatusAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.error.getStatus = this.$t("error.generic_error");
      this.loading.getStatus = false;
    },
    getStatusCompleted(taskContext, taskResult) {
      this.status = taskResult.output;
      this.loading.getStatus = false;
    },
    async listBackupRepositories() {
      this.loading.listBackupRepositories = true;
      this.error.listBackupRepositories = "";
      const taskAction = "list-backup-repositories";
      const eventId = this.getUuid();

      // register to task error
      this.core.$root.$once(
        `${taskAction}-aborted-${eventId}`,
        this.listBackupRepositoriesAborted
      );

      // register to task completion
      this.core.$root.$once(
        `${taskAction}-completed-${eventId}`,
        this.listBackupRepositoriesCompleted
      );

      const res = await to(
        this.createClusterTaskForApp({
          action: taskAction,
          extra: {
            title: this.$t("action." + taskAction),
            isNotificationHidden: true,
            eventId,
          },
        })
      );
      const err = res[0];

      if (err) {
        console.error(`error creating task ${taskAction}`, err);
        this.error.listBackupRepositories = this.getErrorMessage(err);
        this.loading.listBackupRepositories = false;
        return;
      }
    },
    listBackupRepositoriesAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.error.listBackupRepositories = this.$t("error.generic_error");
      this.loading.listBackupRepositories = false;
    },
    listBackupRepositoriesCompleted(taskContext, taskResult) {
      let backupRepositories = taskResult.output.repositories.sort(
        this.sortByProperty("name")
      );
      this.backupRepositories = backupRepositories;
      this.loading.listBackupRepositories = false;
      this.listBackups();
    },
    async listBackups() {
      this.loading.listBackups = true;
      this.error.listBackups = "";
      const taskAction = "list-backups";
      const eventId = this.getUuid();

      // register to task error
      this.core.$root.$once(
        `${taskAction}-aborted-${eventId}`,
        this.listBackupsAborted
      );

      // register to task completion
      this.core.$root.$once(
        `${taskAction}-completed-${eventId}`,
        this.listBackupsCompleted
      );

      const res = await to(
        this.createClusterTaskForApp({
          action: taskAction,
          extra: {
            title: this.$t("action." + taskAction),
            isNotificationHidden: true,
            eventId,
          },
        })
      );
      const err = res[0];

      if (err) {
        console.error(`error creating task ${taskAction}`, err);
        this.error.listBackups = this.getErrorMessage(err);
        this.loading.listBackups = false;
        return;
      }
    },
    listBackupsAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.error.listBackups = this.$t("error.generic_error");
      this.loading.listBackups = false;
    },
    listBackupsCompleted(taskContext, taskResult) {
      let backups = taskResult.output.backups;
      backups.sort(this.sortByProperty("name"));

      // get repository name
      for (const backup of backups) {
        const repo = this.backupRepositories.find(
          (r) => r.id == backup.repository
        );

        if (repo) {
          backup.repoName = repo.name;
        }
      }
      this.backups = backups;
      this.loading.listBackups = false;
    },
  },
};
</script>

<style scoped lang="scss">
@import "../styles/carbon-utils";

.break-word {
  word-wrap: break-word;
  max-width: 30vw;
}

.card-rows {
  text-align: center;
  line-height: 1.6;
}
</style>
