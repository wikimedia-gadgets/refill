const fs = require( 'node:fs' );
const path = require( 'node:path' );

describe( 'Interface language preference', () => {
	async function openPreferences() {
		await $( '#preferences-btn' ).click();
		await $( '.v-select:has(#interface-language-select) .v-select__selection-text' ).waitForDisplayed();
		// The selection text can be visible while the dialog is still scaling.
		const dialog = await $( '.v-dialog .v-overlay__content' );
		await browser.waitUntil( () => browser.execute( ( element ) =>
			!element.classList.contains( 'dialog-transition-enter-active' ) &&
			element.getAnimations().every( ( animation ) =>
				!animation.pending && animation.playState !== 'running'
			), dialog ), {
			timeoutMsg: 'Preferences dialog did not finish opening'
		} );
		await $( '.v-select:has(#interface-language-select)' ).waitForClickable();
	}

	async function selectSpanish() {
		await $( '.v-select:has(#interface-language-select)' ).click();
		await $( '//*[@role="option" and contains(., "es - Spanish")]' ).click();
	}

	async function setInputValue( selector, value ) {
		await $( selector ).click();
		await browser.keys( [ 'Control', 'a' ] );
		await $( selector ).addValue( value );
	}

	beforeEach( async () => {
		await browser.url( '/' );
		await browser.deleteCookies( [ 'TsIntuition_userlang' ] );
	} );

	afterEach( async () => {
		await browser.deleteCookies( [ 'TsIntuition_userlang' ] );
	} );

	it( 'lists every interface language in code order with a readable name', async () => {
		await browser.refresh();
		await openPreferences();
		await $( '.v-select:has(#interface-language-select)' ).click();
		const options = await browser.execute( async () => {
			const list = document.querySelector( '[role="listbox"]' );
			const found = {};
			await new Promise( ( resolve ) => setTimeout( resolve, 300 ) );
			for ( let position = 0; position < list.scrollHeight + list.clientHeight; position += 120 ) {
				list.scrollTop = position;
				list.dispatchEvent( new Event( 'scroll' ) );
				await new Promise( ( resolve ) => setTimeout( resolve, 160 ) );
				list.querySelectorAll( '[role="option"]' ).forEach( ( option ) => {
					found[ option.getAttribute( 'aria-posinset' ) ] = option.textContent.trim();
				} );
			}
			return Object.values( found );
		} );
		const expectedCodes = fs.readdirSync( path.resolve( __dirname, '../../../../../messages' ) )
			.filter( ( file ) => file.endsWith( '.json' ) && file !== 'qqq.json' )
			.map( ( file ) => file.slice( 0, -5 ) ).sort();
		expect( options.map( ( option ) => option.split( ' - ' )[ 0 ] ) ).toEqual( expectedCodes );
		expect( options ).toContain( 'en - English' );
		expect( options ).toContain( 'diq - Zaza' );
		expect( options ).toContain( 'sr-ec - Serbian (Cyrillic)' );
	} );

	it( 'reopens the language menu without blocking the dialog', async () => {
		await browser.refresh();
		await openPreferences();
		const select = await $( '.v-select:has(#interface-language-select)' );
		for ( let attempt = 0; attempt < 3; attempt++ ) {
			await select.click();
			await $( '[role="listbox"]' ).waitForDisplayed();
			await browser.keys( 'Escape' );
			await $( '[role="listbox"]' ).waitForDisplayed( { reverse: true } );
			await select.waitForClickable();
		}
		await expect( $( '#webpack-dev-server-client-overlay' ) ).not.toExist();
		await $( '#save-preferences-btn' ).click();
		await $( '#save-preferences-btn' ).waitForDisplayed( { reverse: true } );
	} );

	it( 'defaults to English for missing and invalid cookies', async () => {
		for ( const value of [ null, 'invalid-language', 'qqq' ] ) {
			if ( value ) {
				await browser.setCookies( { name: 'TsIntuition_userlang', value } );
			} else {
				await browser.deleteCookies( [ 'TsIntuition_userlang' ] );
			}
			await browser.refresh();
			await expect( $( 'h2.tagline' ) ).toHaveText( 'Expand bare references with ease' );
			await openPreferences();
			await expect( $( '.v-select:has(#interface-language-select) .v-select__selection-text' ) ).toHaveText( 'en - English' );
			await browser.refresh();
		}
	} );

	it( 'loads a valid cookie and preserves the selected language after saving', async () => {
		await browser.setCookies( { name: 'TsIntuition_userlang', value: 'es' } );
		await browser.refresh();
		await expect( $( 'h2.tagline' ) ).toHaveText( 'Ampliar las referencias sencillas con facilidad' );
		await setInputValue( '#code-input', 'de' );
		await openPreferences();
		await expect( $( '.v-select:has(#interface-language-select) .v-select__selection-text' ) ).toHaveText( 'es - Spanish' );
		await $( '#save-preferences-btn' ).click();
		await $( '#save-preferences-btn' ).waitForDisplayed( { reverse: true } );
		await expect( $( '#code-input' ) ).toHaveValue( 'es' );
		await browser.refresh();
		await openPreferences();
		await expect( $( '.v-select:has(#interface-language-select) .v-select__selection-text' ) ).toHaveText( 'es - Spanish' );
	} );

	it( 'saves the cookie and changes the interface without reloading', async () => {
		await browser.refresh();
		await setInputValue( '#code-input', 'de' );
		await setInputValue( '#fam-input', 'wiktionary' );
		await browser.execute( () => {
			window.languageTestPage = true;
		} );
		await openPreferences();
		await selectSpanish();
		await expect( $( '#code-input' ) ).toHaveValue( 'de' );
		expect( await browser.getCookies( { name: 'TsIntuition_userlang' } ) ).toHaveLength( 0 );
		await $( '#save-preferences-btn' ).click();
		await $( '#save-preferences-btn' ).waitForDisplayed( { reverse: true } );
		await expect( $( 'h2.tagline' ) ).toHaveText( 'Ampliar las referencias sencillas con facilidad' );
		await expect( $( '#code-input' ) ).toHaveValue( 'es' );
		await expect( $( '#fam-input' ) ).toHaveValue( 'wiktionary' );
		expect( await browser.execute( () => window.languageTestPage ) ).toBe( true );
		const cookies = await browser.getCookies( { name: 'TsIntuition_userlang' } );
		expect( cookies[ 0 ].value ).toBe( 'es' );
		await browser.refresh();
		await expect( $( '#code-input' ) ).toHaveValue( 'es' );
		await openPreferences();
		await expect( $( '.v-select:has(#interface-language-select) .v-select__selection-text' ) ).toHaveText( 'es - Spanish' );
	} );

	it( 'reports a blocked language cookie without closing the dialog', async () => {
		await browser.setCookies( { name: 'TsIntuition_userlang', value: 'en' } );
		await browser.refresh();
		await setInputValue( '#code-input', 'de' );
		await openPreferences();
		await selectSpanish();
		await browser.execute( () => {
			const descriptor = Object.getOwnPropertyDescriptor( Document.prototype, 'cookie' );
			Object.defineProperty( document, 'cookie', {
				configurable: true,
				get() {
					return descriptor.get.call( document );
				},
				set() {}
			} );
		} );
		await $( '#save-preferences-btn' ).click();
		await expect( $( '.v-dialog .v-alert[role="alert"]' ) ).toHaveText(
			expect.stringContaining( 'Could not save the interface language cookie. Check your browser settings and try again.' )
		);
		await expect( $( '#save-preferences-btn' ) ).toBeDisplayed();
		await expect( $( '#code-input' ) ).toHaveValue( 'de' );
	} );

	it( 'uses distinct document language tags for Serbian script variants', async () => {
		for ( const [ cookie, lang ] of [ [ 'sr-ec', 'sr-Cyrl' ], [ 'sr-el', 'sr-Latn' ] ] ) {
			await browser.setCookies( { name: 'TsIntuition_userlang', value: cookie } );
			await browser.refresh();
			await expect( $( 'html' ) ).toHaveAttribute( 'lang', lang );
			await expect( $( 'html' ) ).toHaveAttribute( 'dir', 'ltr' );
		}
	} );

	it( 'updates document and Vuetify direction when the user chooses a language', async () => {
		await browser.setCookies( { name: 'TsIntuition_userlang', value: 'en' } );
		await browser.refresh();
		await openPreferences();
		await $( '.v-select:has(#interface-language-select)' ).click();
		const options = await $( '[role="listbox"]' );
		await options.waitForDisplayed();
		// Vuetify may still scroll the open menu to the selected language and
		// re-render its virtual list, so find and click Arabic in one step.
		await browser.waitUntil( () => browser.execute( ( list ) => {
			const arabic = Array.from( list.querySelectorAll( '[role="option"]' ) )
				.find( ( option ) => option.textContent.includes( 'ar - Arabic' ) );
			if ( arabic ) {
				arabic.click();
				return true;
			}
			list.scrollTop = 0;
			return false;
		}, options ) );
		await expect( $( '.v-select:has(#interface-language-select) .v-select__selection-text' ) ).toHaveText( 'ar - Arabic' );
		await $( '#save-preferences-btn' ).click();

		await expect( $( 'html' ) ).toHaveAttribute( 'dir', 'rtl' );
		await expect( $( 'html' ) ).toHaveAttribute( 'lang', 'ar' );
		const direction = await browser.execute( () => getComputedStyle( document.querySelector( '.v-application' ) ).direction );
		await expect( direction ).toBe( 'rtl' );
	} );
} );
