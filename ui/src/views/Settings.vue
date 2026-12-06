<!--
  Copyright (C) 2022 Nethesis S.r.l.
  Copyright (C) 2026 Genius Dynamics
  SPDX-License-Identifier: GPL-3.0-or-later
-->
<template>
  <cv-grid fullWidth>
    <cv-row>
      <cv-column class="page-title">
        <h2>{{ $t("settings.title") }}</h2>
      </cv-column>
    </cv-row>
    <cv-row v-if="error.getConfiguration">
      <cv-column>
        <NsInlineNotification
          kind="error"
          :title="$t('action.get-configuration')"
          :description="error.getConfiguration"
          :showCloseButton="false"
        />
      </cv-column>
    </cv-row>
    <cv-row>
      <cv-column>
        <cv-tile light>
          <cv-skeleton-text
            v-if="loading.getConfiguration"
            :paragraph="true"
            :line-count="8"
          ></cv-skeleton-text>
          <cv-form v-else @submit.prevent="configureModule">
            <NsInlineNotification
              v-if="!configured"
              kind="info"
              :title="$t('settings.not_configured')"
              :description="$t('settings.not_configured_description')"
              :showCloseButton="false"
            />
            <h4 class="mg-bottom">{{ $t("settings.streams") }}</h4>
            <NsTextInput
              v-model.trim="streamMaxAgeHours"
              type="number"
              min="1"
              max="87600"
              :label="$t('settings.stream_max_age_hours')"
              :helper-text="$t('settings.stream_max_age_hours_helper')"
              :invalid-message="$t(error.stream_max_age_hours)"
              :disabled="isFormDisabled"
              class="mg-bottom maxwidth"
              ref="stream_max_age_hours"
            />
            <h4 class="mg-bottom">{{ $t("settings.dashboard") }}</h4>
            <p class="mg-bottom description">
              {{ $t("settings.dashboard_description") }}
            </p>
            <NsToggle
              value="dashboard"
              :label="$t('settings.dashboard_enabled')"
              v-model="dashboard"
              :disabled="isFormDisabled"
              class="mg-bottom"
              ref="dashboard"
            >
              <template slot="text-left">{{
                $t("settings.disabled")
              }}</template>
              <template slot="text-right">{{
                $t("settings.enabled")
              }}</template>
            </NsToggle>
            <template v-if="dashboard">
              <NsTextInput
                v-model.trim="uiHost"
                :label="$t('settings.ui_host')"
                placeholder="nats.example.org"
                :invalid-message="$t(error.ui_host)"
                :disabled="isFormDisabled"
                class="mg-bottom maxwidth"
                ref="ui_host"
              />
              <NsToggle
                value="letsEncrypt"
                :label="core.$t('apps_lets_encrypt.request_https_certificate')"
                v-model="isLetsEncryptEnabled"
                :disabled="isFormDisabled"
                class="mg-bottom"
              >
                <template #tooltip>
                  <div class="mg-bottom-sm">
                    {{ core.$t("apps_lets_encrypt.lets_encrypt_tips") }}
                  </div>
                  <div class="mg-bottom-sm">
                    <cv-link @click="goToCertificates">
                      {{ core.$t("apps_lets_encrypt.go_to_tls_certificates") }}
                    </cv-link>
                  </div>
                </template>
                <template slot="text-left">{{
                  $t("settings.disabled")
                }}</template>
                <template slot="text-right">{{
                  $t("settings.enabled")
                }}</template>
              </NsToggle>
              <NsToggle
                value="httpToHttps"
                :label="$t('settings.http_to_https')"
                v-model="isHttpToHttpsEnabled"
                :disabled="isFormDisabled"
                class="mg-bottom"
              >
                <template slot="text-left">{{
                  $t("settings.disabled")
                }}</template>
                <template slot="text-right">{{
                  $t("settings.enabled")
                }}</template>
              </NsToggle>
              <NsComboBox
                v-model="oidcProvider"
                :options="providerOptions"
                :title="$t('settings.oidc_provider')"
                :label="$t('settings.oidc_provider_placeholder')"
                :helper-text="$t('settings.oidc_provider_helper')"
                :invalid-message="$t(error.oidc_provider)"
                :disabled="isFormDisabled"
                :auto-filter="true"
                :auto-highlight="true"
                class="mg-bottom maxwidth"
                ref="oidc_provider"
              />
              <NsComboBox
                v-if="oidcProvider && oidcProvider !== 'manual'"
                v-model="oidcDomain"
                :options="domainOptions"
                :title="$t('settings.oidc_domain')"
                :label="$t('settings.oidc_domain_placeholder')"
                :helper-text="$t('settings.oidc_domain_helper')"
                :invalid-message="$t(error.oidc_domain)"
                :disabled="isFormDisabled"
                :auto-filter="true"
                :auto-highlight="true"
                class="mg-bottom maxwidth"
                ref="oidc_domain"
              />
              <template v-if="oidcProvider === 'manual'">
                <NsTextInput
                  v-model.trim="oidcIssuer"
                  :label="$t('settings.oidc_issuer')"
                  placeholder="https://sso.example.org/realms/main"
                  :invalid-message="$t(error.oidc_issuer)"
                  :disabled="isFormDisabled"
                  class="mg-bottom maxwidth"
                  ref="oidc_issuer"
                />
                <NsTextInput
                  v-model.trim="oidcClientId"
                  :label="$t('settings.oidc_client_id')"
                  :invalid-message="$t(error.oidc_client_id)"
                  :disabled="isFormDisabled"
                  class="mg-bottom maxwidth"
                  ref="oidc_client_id"
                />
                <NsTextInput
                  v-model.trim="oidcClientSecret"
                  type="password"
                  :label="$t('settings.oidc_client_secret')"
                  :helper-text="
                    oidcClientSecretSet
                      ? $t('settings.oidc_client_secret_keep')
                      : ''
                  "
                  :invalid-message="$t(error.oidc_client_secret)"
                  :disabled="isFormDisabled"
                  :passwordHideLabel="$t('settings.hide_secret')"
                  :passwordShowLabel="$t('settings.show_secret')"
                  class="mg-bottom maxwidth"
                  ref="oidc_client_secret"
                />
                <p class="mg-bottom description">
                  {{
                    $t("settings.oidc_redirect_uri", {
                      uri: redirectUri,
                    })
                  }}
                </p>
              </template>
              <NsTextInput
                v-model.trim="oidcAllowedGroups"
                :label="$t('settings.oidc_allowed_groups')"
                :helper-text="$t('settings.oidc_allowed_groups_helper')"
                :invalid-message="$t(error.oidc_allowed_groups)"
                :disabled="isFormDisabled"
                class="mg-bottom maxwidth"
                ref="oidc_allowed_groups"
              />
            </template>
            <NsInlineNotification
              v-if="error.configureModule"
              kind="error"
              :title="$t('action.configure-module')"
              :description="error.configureModule"
              :showCloseButton="false"
            />
            <NsInlineNotification
              v-if="validationErrorDetails.length"
              kind="error"
              :title="core.$t('apps_lets_encrypt.cannot_obtain_certificate')"
              :showCloseButton="false"
            >
              <template #description>
                <div
                  v-for="(detail, index) in validationErrorDetails"
                  :key="index"
                >
                  {{ detail }}
                </div>
              </template>
            </NsInlineNotification>
            <NsButton
              kind="primary"
              :icon="Save20"
              :loading="loading.configureModule"
              :disabled="isFormDisabled"
              >{{ $t("settings.save") }}</NsButton
            >
          </cv-form>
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
  UtilService,
  TaskService,
  IconService,
  PageTitleService,
} from "@nethserver/ns8-ui-lib";

export default {
  name: "Settings",
  mixins: [
    TaskService,
    IconService,
    UtilService,
    QueryParamService,
    PageTitleService,
  ],
  pageTitle() {
    return this.$t("settings.title") + " - " + this.appName;
  },
  data() {
    return {
      q: {
        page: "settings",
      },
      urlCheckInterval: null,
      validationErrorDetails: [],
      configured: true,
      streamMaxAgeHours: "168",
      dashboard: false,
      uiHost: "",
      isLetsEncryptEnabled: false,
      isHttpToHttpsEnabled: true,
      oidcProvider: "",
      oidcDomain: "",
      oidcIssuer: "",
      oidcClientId: "",
      oidcClientSecret: "",
      oidcClientSecretSet: false,
      oidcAllowedGroups: "",
      oidcProviders: [],
      userDomains: [],
      loading: {
        getConfiguration: false,
        configureModule: false,
      },
      error: {
        getConfiguration: "",
        configureModule: "",
        stream_max_age_hours: "",
        dashboard: "",
        ui_host: "",
        lets_encrypt: "",
        http2https: "",
        oidc_provider: "",
        oidc_domain: "",
        oidc_issuer: "",
        oidc_client_id: "",
        oidc_client_secret: "",
        oidc_allowed_groups: "",
      },
    };
  },
  computed: {
    ...mapState(["instanceName", "core", "appName"]),
    isFormDisabled() {
      return this.loading.getConfiguration || this.loading.configureModule;
    },
    providerOptions() {
      const options = this.oidcProviders.map((p) => {
        const label = p.ui_name ? `${p.ui_name} (${p.module_id})` : p.module_id;
        return {
          name: p.module_id,
          label: p.host ? `${label} - ${p.host}` : label,
          value: p.module_id,
        };
      });
      options.push({
        name: "manual",
        label: this.$t("settings.oidc_manual"),
        value: "manual",
      });
      return options;
    },
    domainOptions() {
      return this.userDomains.map((d) => ({ name: d, label: d, value: d }));
    },
    redirectUri() {
      return `https://${this.uiHost || "<host>"}/oauth2/callback`;
    },
  },
  created() {
    this.getConfiguration();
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
  methods: {
    goToCertificates() {
      this.core.$router.push("/settings/tls-certificates");
    },
    async getConfiguration() {
      this.loading.getConfiguration = true;
      this.error.getConfiguration = "";
      const taskAction = "get-configuration";
      const eventId = this.getUuid();

      this.core.$root.$once(
        `${taskAction}-aborted-${eventId}`,
        this.getConfigurationAborted
      );
      this.core.$root.$once(
        `${taskAction}-completed-${eventId}`,
        this.getConfigurationCompleted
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
        this.error.getConfiguration = this.getErrorMessage(err);
        this.loading.getConfiguration = false;
        return;
      }
    },
    getConfigurationAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.error.getConfiguration = this.$t("error.generic_error");
      this.loading.getConfiguration = false;
    },
    getConfigurationCompleted(taskContext, taskResult) {
      const config = taskResult.output;
      this.configured = config.configured;
      this.streamMaxAgeHours = String(config.stream_max_age_hours);
      this.dashboard = config.dashboard;
      this.uiHost = config.ui_host;
      this.isLetsEncryptEnabled = config.lets_encrypt;
      this.isHttpToHttpsEnabled = config.http2https;
      this.oidcProviders = config.oidc_providers;
      this.userDomains = config.user_domains;
      this.oidcProvider = config.oidc_provider;
      this.oidcDomain = config.oidc_domain;
      this.oidcIssuer =
        config.oidc_provider === "manual" ? config.oidc_issuer : "";
      this.oidcClientId =
        config.oidc_provider === "manual" ? config.oidc_client_id : "";
      this.oidcClientSecret = "";
      this.oidcClientSecretSet = config.oidc_client_secret_set;
      this.oidcAllowedGroups = config.oidc_allowed_groups.join(", ");
      this.loading.getConfiguration = false;
    },
    validateConfigureModule() {
      this.clearErrors(this);
      this.validationErrorDetails = [];
      let isValidationOk = true;
      const fail = (field, message) => {
        this.error[field] = message;
        if (isValidationOk) {
          this.focusElement(field);
        }
        isValidationOk = false;
      };
      const hours = Number(this.streamMaxAgeHours);
      if (!Number.isInteger(hours) || hours < 1 || hours > 87600) {
        fail("stream_max_age_hours", "settings.stream_max_age_hours_invalid");
      }
      if (this.dashboard) {
        if (!this.uiHost) {
          fail("ui_host", "common.required");
        }
        if (!this.oidcProvider) {
          fail("oidc_provider", "common.required");
        } else if (this.oidcProvider === "manual") {
          if (!this.oidcIssuer) {
            fail("oidc_issuer", "common.required");
          } else if (!this.oidcIssuer.startsWith("https://")) {
            fail("oidc_issuer", "settings.oidc_issuer_invalid");
          }
          if (!this.oidcClientId) {
            fail("oidc_client_id", "common.required");
          }
          if (!this.oidcClientSecret && !this.oidcClientSecretSet) {
            fail("oidc_client_secret", "common.required");
          }
        } else if (!this.oidcDomain) {
          fail("oidc_domain", "common.required");
        }
      }
      return isValidationOk;
    },
    configureModuleValidationFailed(validationErrors) {
      this.loading.configureModule = false;
      let focusAlreadySet = false;
      for (const validationError of validationErrors) {
        const param = validationError.parameter;
        if (validationError.details) {
          this.validationErrorDetails = validationError.details
            .split("\n")
            .filter((detail) => detail.trim() !== "");
        } else {
          this.error[param] = "settings." + validationError.error;
          if (!focusAlreadySet) {
            this.focusElement(param);
            focusAlreadySet = true;
          }
        }
      }
    },
    async configureModule() {
      if (!this.validateConfigureModule()) {
        return;
      }
      this.loading.configureModule = true;
      const taskAction = "configure-module";
      const eventId = this.getUuid();

      this.core.$root.$once(
        `${taskAction}-aborted-${eventId}`,
        this.configureModuleAborted
      );
      this.core.$root.$once(
        `${taskAction}-validation-failed-${eventId}`,
        this.configureModuleValidationFailed
      );
      this.core.$root.$once(
        `${taskAction}-completed-${eventId}`,
        this.configureModuleCompleted
      );

      const data = {
        stream_max_age_hours: Number(this.streamMaxAgeHours),
        dashboard: this.dashboard,
      };
      if (this.dashboard) {
        Object.assign(data, {
          ui_host: this.uiHost,
          lets_encrypt: this.isLetsEncryptEnabled,
          http2https: this.isHttpToHttpsEnabled,
          oidc_provider: this.oidcProvider,
          oidc_allowed_groups: this.oidcAllowedGroups
            .split(",")
            .map((g) => g.trim())
            .filter((g) => g),
        });
        if (this.oidcProvider === "manual") {
          Object.assign(data, {
            oidc_issuer: this.oidcIssuer,
            oidc_client_id: this.oidcClientId,
            oidc_client_secret: this.oidcClientSecret,
          });
        } else {
          data.oidc_domain = this.oidcDomain;
        }
      }

      const res = await to(
        this.createModuleTaskForApp(this.instanceName, {
          action: taskAction,
          data,
          extra: {
            title: this.$t("settings.instance_configuration", {
              instance: this.instanceName,
            }),
            description: this.$t("settings.configuring"),
            eventId,
          },
        })
      );
      const err = res[0];

      if (err) {
        console.error(`error creating task ${taskAction}`, err);
        this.error.configureModule = this.getErrorMessage(err);
        this.loading.configureModule = false;
        return;
      }
    },
    configureModuleAborted(taskResult, taskContext) {
      console.error(`${taskContext.action} aborted`, taskResult);
      this.error.configureModule = this.$t("error.generic_error");
      this.loading.configureModule = false;
    },
    configureModuleCompleted() {
      this.loading.configureModule = false;
      this.getConfiguration();
    },
  },
};
</script>

<style scoped lang="scss">
@import "../styles/carbon-utils";
.mg-bottom {
  margin-bottom: $spacing-06;
}

.maxwidth {
  max-width: 38rem;
}

.description {
  max-width: 38rem;
}
</style>
