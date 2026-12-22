const languageCookie = 'TsIntuition_userlang';
const footerLinks = [
	[ 'help-btn', 'https://en.wikipedia.org/wiki/Wikipedia:ReFill', 'Help' ],
	[ 'bug-report-btn', 'https://phabricator.wikimedia.org/maniphest/task/edit/form/1/?tags=Tool-refill', 'Report a bug' ],
	[ 'talk-page-btn', 'https://en.wikipedia.org/wiki/Wikipedia_talk:ReFill', 'Discussion' ],
	[ 'source-code-btn', 'https://github.com/wikimedia-gadgets/refill', 'Source code' ],
	[ 'license-btn', 'https://github.com/wikimedia-gadgets/refill/blob/master/LICENSE.md', 'License (BSD-2-Clause)' ]
];

async function footerLayout() {
	return browser.execute( () => {
		const footer = document.querySelector( '#app-footer' );
		const main = document.querySelector( 'main' );
		const viewportWidth = document.documentElement.clientWidth;
		const rectangles = Array.from( footer.querySelectorAll( 'a' ), ( link ) => link.getBoundingClientRect() );
		return {
			pageFits: document.documentElement.scrollWidth <= viewportWidth,
			footerFollowsMain: footer.getBoundingClientRect().top >= main.getBoundingClientRect().bottom - 1,
			linksFit: rectangles.every( ( rect ) => rect.left >= 0 && rect.right <= viewportWidth ),
			touchTargetsFit: rectangles.every( ( rect ) => rect.width >= 48 && rect.height >= 48 ),
			linksWrap: new Set( rectangles.map( ( rect ) => rect.top ) ).size > 1
		};
	} );
}

async function expectFooterLinks() {
	await expect( $( 'footer#app-footer' ) ).toBeDisplayed();
	const footerNav = await $( '#app-footer nav' );
	await expect( footerNav ).toHaveAttribute( 'aria-label', 'ReFill resources' );
	await expect( ( await footerNav.$$( 'a' ) ).length ).toBe( footerLinks.length );
	for ( const [ id, href, label ] of footerLinks ) {
		const link = await footerNav.$( 'a#' + id );
		await expect( link ).toHaveAttribute( 'href', href );
		const text = await link.$( 'span' );
		await expect( text ).toBeDisplayed();
		await expect( text ).toHaveText( label );
		await expect( await link.getComputedLabel() ).toBe( label );
	}
}

async function mockStatusStream( taskId, frame ) {
	const stream = await browser.mock( '**/statusStream/fixWikipage/' + taskId );
	stream.respond( [ frame, { flag: 'END' } ], {
		fetchResponse: false,
		statusCode: 200,
		headers: { 'content-type': 'application/json', 'access-control-allow-origin': '*' }
	} );
	return stream;
}

describe( 'Application footer', () => {
	let context;

	async function openAt( path, width, height, language = 'en' ) {
		await browser.setCookies( { name: languageCookie, value: language, path: '/' } );
		await browser.browsingContextSetViewport( { context, viewport: { width, height } } );
		await browser.url( path );
		const viewport = await browser.execute( () => ( { width: window.innerWidth, height: window.innerHeight } ) );
		await expect( viewport ).toEqual( { width, height } );
	}

	beforeEach( async () => {
		context = await browser.getWindowHandle();
		await browser.url( '/' );
	} );

	afterEach( async () => {
		try {
			await browser.deleteCookies( languageCookie );
		} finally {
			await browser.browsingContextSetViewport( { context, viewport: null } );
		}
	} );

	it( 'keeps the title below the toolbar on a wide, short homepage', async () => {
		await openAt( '/', 3840, 820 );
		await $( '#page-input' ).waitForDisplayed();
		await expectFooterLinks();
		const clearance = await browser.execute( () => {
			const toolbar = document.querySelector( '#app-header' ).getBoundingClientRect();
			const title = document.querySelector( '#page-title' ).getBoundingClientRect();
			return title.top - toolbar.bottom;
		} );
		await expect( clearance ).toBeGreaterThanOrEqual( 0 );
		await expect( await footerLayout() ).toEqual( {
			pageFits: true, footerFollowsMain: true, linksFit: true, touchTargetsFit: true, linksWrap: false
		} );
	} );

	for ( const width of [ 320, 375 ] ) {
		it( 'wraps and fits all five visible links at ' + width + ' CSS pixels', async () => {
			await openAt( '/', width, 640 );
			await expectFooterLinks();
			await expect( await footerLayout() ).toEqual( {
				pageFits: true, footerFollowsMain: true, linksFit: true, touchTargetsFit: true, linksWrap: true
			} );
		} );
	}

	it( 'keeps the license identifier readable in a narrow right-to-left layout', async () => {
		await openAt( '/', 320, 640, 'ar' );
		await expect( $( 'html' ) ).toHaveAttribute( 'dir', 'rtl' );
		const license = await $( '#app-footer a#license-btn span' );
		await expect( license ).toBeDisplayed();
		await expect( license ).toHaveText( expect.stringContaining( 'BSD-2-Clause' ) );
		await expect( await footerLayout() ).toEqual( {
			pageFits: true, footerFollowsMain: true, linksFit: true, touchTargetsFit: true, linksWrap: true
		} );
	} );

	it( 'shows keyboard focus as Tab moves through the footer links', async () => {
		await openAt( '/', 1280, 900 );
		const preferences = await $( '#preferences-btn' );
		await preferences.waitForDisplayed();
		await browser.execute( ( button ) => button.focus(), preferences );
		for ( const [ id ] of footerLinks ) {
			await browser.keys( 'Tab' );
			const link = await $( '#app-footer a#' + id );
			await expect( link ).toBeFocused();
			const hasOutline = await browser.execute( ( element ) => {
				const style = getComputedStyle( element );
				return element.matches( ':focus-visible' ) && style.outlineStyle === 'solid' && parseFloat( style.outlineWidth ) >= 2;
			}, link );
			await expect( hasOutline ).toBe( true );
		}
	} );

	it( 'shows the footer after a failed result', async () => {
		const stream = await mockStatusStream( 'footer-redirect', {
			state: 'FAILURE',
			info: { error: { code: 'redirect' } }
		} );
		try {
			await openAt( '/result/fixWikipage/footer-redirect', 1280, 900 );
			await expect( $( '.progress-description' ) ).toHaveText( 'This page is a redirect. Enter the destination page instead.' );
			await expectFooterLinks();
		} finally {
			await stream.restore();
		}
	} );

	it( 'lets users scroll to the footer below a successful diff and its controls', async () => {
		const inputWikitext = 'See <ref>https://example.org</ref>.';
		const outputWikitext = 'See <ref>{{cite web |url=https://example.org |title=Example}}</ref>.';
		const stream = await mockStatusStream( 'footer-success', {
			state: 'SUCCESS',
			info: {
				origWikicode: inputWikitext,
				wikicode: outputWikitext,
				wikipage: {
					path: '/w', domain: 'en.wikipedia.org', protocol: 'https',
					upage: 'Example', editTime: '20200101000000', startTime: '20200102000000'
				}
			}
		} );
		try {
			await openAt( '/result/fixWikipage/footer-success', 1280, 480 );
			await expect( $( '.progress-wrapper' ) ).toHaveText( 'Success' );
			await expect( $( '#wikEdDiffContainer' ) ).toBeDisplayed();
			await expect( ( await $$( '.wikEdDiffInsert' ) ).length ).toBeGreaterThan( 0 );
			await expect( $( '#result-wikicode' ) ).toHaveValue( outputWikitext );
			await expect( $( '#preview-and-save-btn' ) ).toBeEnabled();
			const belowContent = await browser.execute( () => {
				const footer = document.querySelector( '#app-footer' ).getBoundingClientRect();
				const diff = document.querySelector( '#wikEdDiffContainer' ).getBoundingClientRect();
				const controls = document.querySelector( '.action-card' ).getBoundingClientRect();
				return footer.top >= Math.max( diff.bottom, controls.bottom, window.innerHeight ) - 1;
			} );
			await expect( belowContent ).toBe( true );
			await $( '#app-footer' ).scrollIntoView();
			await expect( $( '#license-btn' ) ).toBeDisplayedInViewport();
			await expectFooterLinks();
		} finally {
			await stream.restore();
		}
	} );
} );
