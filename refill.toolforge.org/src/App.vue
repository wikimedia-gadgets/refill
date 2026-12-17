<template>
	<div>
		<v-app>
			<v-toolbar
				id="app-header"
				color="primary"
				elevation="4">
				<v-toolbar-title><a :href="$config.publicPath">{{ msg( 'appname' ) }}</a></v-toolbar-title>
			</v-toolbar>

			<v-main>
				<v-container fluid class="d-flex">
					<v-row align="center">
						<router-view v-slot="{ Component }">
							<transition name="slide">
								<component :is="Component" />
							</transition>
						</router-view>
					</v-row>
				</v-container>
			</v-main>

			<v-footer
				id="app-footer"
				class="flex-grow-0 justify-center">
				<nav class="footer-links" :aria-label="msg( 'footer-navigation' )">
					<a
						v-for="link in footerLinks"
						:id="link.id"
						:key="link.id"
						:href="link.href">
						<v-icon aria-hidden="true">{{ link.icon }}</v-icon>
						<span dir="auto">{{ msg( ...link.message ) }}</span>
					</a>
				</nav>
			</v-footer>
		</v-app>
	</div>
</template>

<script>
import { bugReportUrl } from './links';

const footerLinks = [
	{
		id: 'help-btn',
		href: 'https://en.wikipedia.org/wiki/Wikipedia:ReFill',
		icon: 'help',
		message: [ 'footer-help' ]
	},
	{
		id: 'bug-report-btn',
		href: bugReportUrl,
		icon: 'bug_report',
		message: [ 'footer-bug-report' ]
	},
	{
		id: 'talk-page-btn',
		href: 'https://en.wikipedia.org/wiki/Wikipedia_talk:ReFill',
		icon: 'chat_bubble',
		message: [ 'footer-talk-page' ]
	},
	{
		id: 'source-code-btn',
		href: 'https://github.com/wikimedia-gadgets/refill',
		icon: 'code',
		message: [ 'footer-source-code' ]
	},
	{
		id: 'license-btn',
		href: 'https://github.com/wikimedia-gadgets/refill/blob/master/LICENSE.md',
		icon: 'gavel',
		message: [ 'footer-license', 'BSD-2-Clause' ]
	}
];

export default {
	name: 'App',
	data() {
		return {
			footerLinks
		};
	}
};
</script>

<style scoped>
.footer-links {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 0.5rem;
  min-inline-size: 0;
}
.footer-links a {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  min-inline-size: 0;
  min-block-size: 48px;
  max-inline-size: 100%;
  padding: 0.25rem 0.5rem;
  color: inherit;
  text-decoration: none;
}
.footer-links a:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: 2px;
}
.footer-links a > span {
  overflow-wrap: anywhere;
  text-decoration: underline;
  text-underline-offset: 0.15em;
}
</style>

<style lang="scss">
.nl {
  color: inherit !important;
  text-decoration: none !important;
}
.v-main {
  display: flex;
}
h1, h2 {
  margin: 0;
}
.v-card-text {
  color: rgba(var(--v-theme-on-surface), var(--v-medium-emphasis-opacity));
}
.v-card-text .v-field {
  color: rgba(var(--v-theme-on-surface), var(--v-high-emphasis-opacity));
}
.v-toolbar-title a {
  color: white !important;
  text-decoration: none !important;
}
</style>
