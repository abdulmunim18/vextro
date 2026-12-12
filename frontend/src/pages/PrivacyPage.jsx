import InformationPage from "../components/InformationPage";

const sections = [
  {
    title: "Information we handle",
    content: [
      "VEXTRO may process account details you provide, saved product preferences, price-alert settings and basic technical information needed to operate and secure the service.",
    ],
  },
  {
    title: "How information is used",
    content: [
      "We use information to provide product comparisons, personalize alerts, maintain account access, improve platform reliability and protect the service from misuse.",
    ],
  },
  {
    title: "Activity used for recommendations",
    content: [
      "While you are signed in with a consumer account, VEXTRO records the products you view, compare or open in a store, and your product searches. Together with your saved products and price alerts, activity from the last 180 days is used to rank the recommendations shown to you. Visitors who are not signed in are not recorded.",
    ],
  },
  {
    title: "Data sharing and retention",
    content: [
      "We do not present personal information for sale. Information may be processed by service providers needed to operate VEXTRO or disclosed when required by applicable law. We retain data only for as long as it is reasonably needed for the purpose it was collected.",
    ],
  },
  {
    title: "Your choices",
    content: [
      "You can update relevant account information and alert preferences from the platform, and delete your recorded activity at any time with “Clear my activity history” on the Recommendations page. For privacy questions or requests, contact the VEXTRO team through the contact page.",
    ],
  },
];

function PrivacyPage() {
  return (
    <InformationPage
      eyebrow="Last updated December 8, 2026"
      title="Privacy policy"
      intro="This page explains the types of information VEXTRO may process and the principles used to protect it."
      sections={sections}
    />
  );
}

export default PrivacyPage;
